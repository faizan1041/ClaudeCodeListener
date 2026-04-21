"""HTTP clients for the Control Centre and the three social agents.

- `ControlCentreClient` — start/stop/status of agent processes via the Control
  Centre API at :8400. We only wrap what the orchestrator needs.
- `SocialAgentClient` — hits an individual social agent's FastAPI directly
  (Instagram :8421, LinkedIn :8424, TikTok :8423). Handles session create,
  status poll, stop, content drafts, DM run.

Both use `httpx.Client` (sync) because APScheduler jobs run in worker threads
and the orchestrator's control flow is naturally sequential per slot.
"""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)


# ── agent registry (mirrors Control Centre's AGENTS list for the ones we drive) ──

@dataclass(frozen=True)
class AgentSpec:
    id: str            # Control Centre id (e.g. "instagram")
    port: int          # local HTTP port
    supports_niche: bool
    supports_content: bool
    supports_dm: bool


AGENT_SPECS: dict[str, AgentSpec] = {
    "instagram": AgentSpec("instagram", 8421, supports_niche=True,  supports_content=True,  supports_dm=True),
    "linkedin":  AgentSpec("linkedin",  8424, supports_niche=True,  supports_content=True,  supports_dm=True),
    "tiktok":    AgentSpec("tiktok",    8423, supports_niche=False, supports_content=False, supports_dm=False),
}


def get_agent_spec(agent_id: str) -> AgentSpec:
    if agent_id not in AGENT_SPECS:
        raise ValueError(f"unknown agent id: {agent_id!r} (known: {list(AGENT_SPECS)})")
    return AGENT_SPECS[agent_id]


# ── Control Centre client ────────────────────────────────────────────────

class ControlCentreClient:
    """Thin wrapper around /api/agents/{id}/start|stop|status.

    Control Centre currently protects write endpoints with cookie-session auth
    (see control-centre/execution/control_centre.py lines 49-51, 584-601).
    If a bearer token is configured via CONTROL_CENTRE_API_KEY it is sent
    anyway — the build-time verification step in the plan documents how to
    reconcile this if cookie auth blocks programmatic callers.
    """

    def __init__(self, base_url: str | None = None, api_key: str | None = None,
                 timeout: float = 15.0):
        self.base_url = (base_url or os.getenv("CONTROL_CENTRE_URL", "http://localhost:8400")).rstrip("/")
        self.api_key = api_key or os.getenv("CONTROL_CENTRE_API_KEY")
        self._client = httpx.Client(timeout=timeout, headers=self._headers())

    def _headers(self) -> dict[str, str]:
        h = {"Accept": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def close(self) -> None:
        self._client.close()

    def status(self, agent_id: str) -> dict[str, Any]:
        r = self._client.get(f"{self.base_url}/api/agents/{agent_id}/status")
        r.raise_for_status()
        return r.json()

    def start(self, agent_id: str) -> dict[str, Any]:
        r = self._client.post(f"{self.base_url}/api/agents/{agent_id}/start")
        r.raise_for_status()
        return r.json()

    def stop(self, agent_id: str) -> dict[str, Any]:
        r = self._client.post(f"{self.base_url}/api/agents/{agent_id}/stop")
        r.raise_for_status()
        return r.json()

    def ensure_running(self, agent_id: str, *, startup_timeout: float = 60.0,
                       poll_interval: float = 2.0) -> None:
        """Make sure the target agent's HTTP server is up. If not, tell Control
        Centre to start it and poll its health URL until it responds 2xx."""
        spec = get_agent_spec(agent_id)
        health_url = f"http://localhost:{spec.port}/"

        if _probe(health_url):
            return

        logger.info("[social_client] %s not healthy, asking Control Centre to start it", agent_id)
        try:
            self.start(agent_id)
        except httpx.HTTPError as e:
            raise RuntimeError(f"Control Centre start failed for {agent_id}: {e}") from e

        deadline = time.monotonic() + startup_timeout
        while time.monotonic() < deadline:
            if _probe(health_url):
                return
            time.sleep(poll_interval)
        raise RuntimeError(f"{agent_id} did not become healthy within {startup_timeout}s")


def _probe(url: str, timeout: float = 2.0) -> bool:
    try:
        r = httpx.get(url, timeout=timeout)
        return 200 <= r.status_code < 300
    except httpx.HTTPError:
        return False


# ── Social-agent client ──────────────────────────────────────────────────

# Terminal statuses the social agents use (see instagram_server.py:585-592 etc.)
TERMINAL_STATUSES = {"completed", "stopped", "blocked", "failed"}


class SocialAgentClient:
    """Per-agent client. One instance per agent id (the port is derived from the id)."""

    def __init__(self, agent_id: str, *, timeout: float = 30.0):
        self.spec = get_agent_spec(agent_id)
        self.base_url = f"http://localhost:{self.spec.port}"
        self._client = httpx.Client(timeout=timeout)

    def close(self) -> None:
        self._client.close()

    # session endpoints ----------------------------------------------------

    def start_session(self, *, mode: str, seed: str | None = None, duration: int = 30,
                      headless: bool = True, niche: str | None = None,
                      location: str | None = None) -> dict[str, Any]:
        """POST /api/sessions. Returns the response dict (includes `id`)."""
        body: dict[str, Any] = {"mode": mode, "duration": duration, "headless": headless}
        if seed is not None:
            body["seed"] = seed
        if self.spec.supports_niche:
            if niche is not None:
                body["niche"] = niche
            if location is not None:
                body["location"] = location
        r = self._client.post(f"{self.base_url}/api/sessions", json=body)
        r.raise_for_status()
        return r.json()

    def get_session(self, session_id: str) -> dict[str, Any]:
        r = self._client.get(f"{self.base_url}/api/sessions/{session_id}")
        r.raise_for_status()
        return r.json()

    def stop_session(self, session_id: str) -> dict[str, Any]:
        r = self._client.post(f"{self.base_url}/api/sessions/{session_id}/stop")
        # 404 is acceptable — means the agent already finished.
        if r.status_code == 404:
            return {"status": "not_found"}
        r.raise_for_status()
        return r.json()

    def poll_until_done(self, session_id: str, *, duration_minutes: int,
                        poll_interval: float = 15.0, grace_minutes: int = 3) -> dict[str, Any]:
        """Block until the session reaches a terminal status, or the duration
        (plus a small grace window) elapses. Returns the final session dict."""
        deadline = time.monotonic() + (duration_minutes + grace_minutes) * 60
        last: dict[str, Any] = {}
        while time.monotonic() < deadline:
            try:
                last = self.get_session(session_id)
            except httpx.HTTPError as e:
                logger.warning("[social_client] poll error %s: %s", session_id, e)
                time.sleep(poll_interval)
                continue
            if last.get("status") in TERMINAL_STATUSES:
                return last
            time.sleep(poll_interval)

        # Deadline hit — ask the agent to stop, then return whatever we have.
        logger.warning("[social_client] deadline hit for %s, requesting stop", session_id)
        try:
            self.stop_session(session_id)
        except httpx.HTTPError:
            pass
        try:
            return self.get_session(session_id)
        except httpx.HTTPError:
            return last or {"status": "unknown", "id": session_id}

    # content drafts (IG/LI only) -----------------------------------------

    def start_content_draft(self, *, description: str,
                            whatsapp_jid: str | None = None) -> dict[str, Any]:
        if not self.spec.supports_content:
            raise ValueError(f"{self.spec.id} does not support content drafts")
        body: dict[str, Any] = {"description": description}
        if whatsapp_jid:
            body["whatsapp_jid"] = whatsapp_jid
        r = self._client.post(f"{self.base_url}/api/content/drafts", json=body)
        r.raise_for_status()
        return r.json()

    # DM run (IG/LI only) --------------------------------------------------

    def start_dm_run(self, *, dry_run: bool = True, cap: int | None = None,
                     headless: bool = True) -> dict[str, Any]:
        if not self.spec.supports_dm:
            raise ValueError(f"{self.spec.id} does not support DM runs")
        body: dict[str, Any] = {"dry_run": dry_run, "headless": headless}
        if cap is not None:
            body["cap"] = cap
        r = self._client.post(f"{self.base_url}/api/dm/run", json=body)
        r.raise_for_status()
        return r.json()
