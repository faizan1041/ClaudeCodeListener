"""Orchestrator — the "team lead" brain of the Listener.

Responsibilities:
  plan_day(date)      → ask Claude for today's day plan, persist it
  schedule_plan(...)  → register an APScheduler job per slot
  execute_slot(...)   → fire one slot: ensure agent is up, dispatch, poll, record
  digest_results(...) → summarise a date's slot_runs for the next prompt

The "Claude" call goes through the existing llm_service.get_llm_response, so the
orchestrator inherits the Listener's LLM_BACKEND toggle (claude vs ollama
fallback) for free.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from datetime import date as date_cls, datetime, time as dt_time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

# Make sibling modules importable when this file is imported as a top-level
# module from chat_webhook.py (which is how FastAPI runs).
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import db                          # noqa: E402
from social_client import (         # noqa: E402
    AGENT_SPECS, ControlCentreClient, SocialAgentClient,
)

logger = logging.getLogger(__name__)

BASE_DIR = _HERE.parent
DIRECTIVES_DIR = BASE_DIR / "directives"
PLANS_DIR = BASE_DIR / ".tmp" / "day_plans"
PLANS_DIR.mkdir(parents=True, exist_ok=True)

# Each agent has its own independent brief. Add/remove entries here if you
# ever support a new platform (key must match the Control Centre agent id).
BRIEF_PATHS: dict[str, Path] = {
    "instagram": DIRECTIVES_DIR / "brief_instagram.md",
    "linkedin":  DIRECTIVES_DIR / "brief_linkedin.md",
    "tiktok":    DIRECTIVES_DIR / "brief_tiktok.md",
}
ORCHESTRATOR_SOP_PATH = DIRECTIVES_DIR / "team_orchestrator.md"

DEFAULT_TZ = os.getenv("ORCHESTRATOR_TIMEZONE", "Asia/Karachi")


# ── planning ─────────────────────────────────────────────────────────────

def plan_day(target_date: str | None = None, dry_run: bool = False) -> dict:
    """Generate today's (or a specific date's) day plan.

    Calls Claude via llm_service, parses the JSON response, persists to
    .tmp/day_plans/<date>.json and the day_plans table (unless dry_run).
    Returns the parsed plan dict.
    """
    tz = ZoneInfo(DEFAULT_TZ)
    d = target_date or datetime.now(tz).date().isoformat()

    briefs = _load_briefs()
    if not briefs:
        raise FileNotFoundError(
            f"no agent briefs found in {DIRECTIVES_DIR}; expected at least one of "
            f"{[p.name for p in BRIEF_PATHS.values()]}"
        )
    sop = _read_or_raise(ORCHESTRATOR_SOP_PATH, "team_orchestrator.md")
    digest = digest_results(days=7)

    prompt = _build_planning_prompt(date=d, timezone_name=DEFAULT_TZ,
                                    briefs=briefs, sop=sop, digest=digest)

    # Lazy import so that loading this module doesn't pull subprocess/httpx
    # indirectly during test setups that don't need the LLM path.
    from llm_service import get_llm_response

    logger.info("[orchestrator] planning %s (dry_run=%s)", d, dry_run)
    raw, _ = get_llm_response(prompt)
    plan = _parse_plan_json(raw)

    # Backfill defaults and validate.
    plan.setdefault("date", d)
    plan.setdefault("timezone", DEFAULT_TZ)
    plan.setdefault("slots", [])
    _validate_plan(plan)

    if not dry_run:
        _write_plan_file(plan)
        db.save_day_plan(plan)
        for slot in plan["slots"]:
            db.upsert_slot(slot, plan["date"])

    return plan


def _build_planning_prompt(*, date: str, timezone_name: str,
                           briefs: dict[str, str], sop: str, digest: dict) -> str:
    brief_sections = "\n\n".join(
        f"=== BRIEF: {agent} (directives/brief_{agent}.md) ===\n{text}"
        for agent, text in briefs.items()
    )
    agent_list = ", ".join(sorted(briefs))
    return (
        "You are the team lead for a small social-media operation with "
        f"independent agendas for each platform. You have briefs for: {agent_list}. "
        "Treat each brief as its own self-contained agenda — do NOT cross-pollinate "
        "voice, topics, or targets between platforms. Follow the SOP to produce "
        "today's day plan. Return ONLY the JSON object specified in the SOP — no "
        "prose, no code fences, no commentary before or after.\n\n"
        f"TODAY: {date}\nTIMEZONE: {timezone_name}\n\n"
        f"=== SOP (directives/team_orchestrator.md) ===\n{sop}\n\n"
        f"{brief_sections}\n\n"
        f"=== LAST 7 DAYS DIGEST ===\n{json.dumps(digest, indent=2)}\n\n"
        "Now emit today's day plan JSON:"
    )


def _load_briefs() -> dict[str, str]:
    """Read whichever per-agent briefs exist in directives/. Missing files are
    skipped silently (the planner will note the gap in its rationale)."""
    out: dict[str, str] = {}
    for agent, path in BRIEF_PATHS.items():
        if path.exists():
            out[agent] = path.read_text()
    return out


_JSON_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _parse_plan_json(raw: str) -> dict:
    """Accept either bare JSON or JSON inside ```...``` fences."""
    if not raw:
        raise ValueError("empty response from LLM")
    text = raw.strip()
    # Fenced?
    m = _JSON_FENCE.search(text)
    if m:
        text = m.group(1)
    # First-brace fallback: some models prefix "Here is the plan:" despite instructions.
    if not text.lstrip().startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError(f"no JSON object found in LLM response: {raw[:200]}...")
        text = text[start : end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"day plan JSON invalid: {e}; text={text[:500]}") from e


def _validate_plan(plan: dict) -> None:
    if "slots" not in plan or not isinstance(plan["slots"], list):
        raise ValueError("plan missing 'slots' list")
    seen_ids: set[str] = set()
    for i, slot in enumerate(plan["slots"]):
        for key in ("id", "agent", "start_at", "kind"):
            if key not in slot:
                raise ValueError(f"slot[{i}] missing required field '{key}'")
        if slot["agent"] not in AGENT_SPECS:
            raise ValueError(f"slot[{i}] has unknown agent '{slot['agent']}'")
        if slot["kind"] not in ("engagement", "content_draft", "dm_campaign"):
            raise ValueError(f"slot[{i}] has unknown kind '{slot['kind']}'")
        if slot["id"] in seen_ids:
            raise ValueError(f"duplicate slot id '{slot['id']}'")
        seen_ids.add(slot["id"])
        m = re.match(r"^(\d{2}):(\d{2})$", slot["start_at"])
        if not m or not (0 <= int(m.group(1)) <= 23 and 0 <= int(m.group(2)) <= 59):
            raise ValueError(f"slot[{i}] start_at must be HH:MM (00:00-23:59), got '{slot['start_at']}'")


def _write_plan_file(plan: dict) -> Path:
    path = PLANS_DIR / f"{plan['date']}.json"
    path.write_text(json.dumps(plan, indent=2))
    return path


def _read_or_raise(path: Path, label: str) -> str:
    if not path.exists():
        raise FileNotFoundError(f"{label} not found at {path}")
    return path.read_text()


# ── scheduling ───────────────────────────────────────────────────────────

def schedule_plan(scheduler, plan: dict) -> list[str]:
    """Register one APScheduler `date` job per slot. Returns the scheduled job ids.

    Idempotent for the same day: clears previously-scheduled slot jobs for this
    plan's date before adding the new ones.
    """
    tz = ZoneInfo(plan.get("timezone", DEFAULT_TZ))
    plan_date = date_cls.fromisoformat(plan["date"])

    # Remove any existing jobs for this date.
    prefix = f"slot-{plan['date']}-"
    for job in list(scheduler.get_jobs()):
        if job.id.startswith(prefix):
            scheduler.remove_job(job.id)

    now = datetime.now(tz)
    scheduled: list[str] = []
    for slot in plan["slots"]:
        hh, mm = slot["start_at"].split(":")
        run_at = datetime.combine(plan_date, dt_time(int(hh), int(mm)), tzinfo=tz)
        if run_at <= now:
            logger.info("[orchestrator] skipping past slot %s (%s)",
                        slot["id"], slot["start_at"])
            db.mark_slot(slot["id"], status="skipped_past",
                         error="start_at already passed at scheduling time")
            continue
        job_id = f"{prefix}{slot['id']}"
        scheduler.add_job(
            execute_slot,
            "date",
            run_date=run_at,
            args=[slot, plan["date"]],
            id=job_id,
            replace_existing=True,
            misfire_grace_time=300,
            coalesce=True,
        )
        db.mark_slot(slot["id"], status="scheduled")
        scheduled.append(job_id)
    logger.info("[orchestrator] scheduled %d slot(s) for %s", len(scheduled), plan["date"])
    return scheduled


# ── execution ────────────────────────────────────────────────────────────

def execute_slot(slot: dict, plan_date: str) -> dict:
    """Fire a single slot. This is the APScheduler job body.

    1. Ensure the target agent is running (via Control Centre).
    2. Dispatch based on kind:
       - engagement     → POST /api/sessions, then poll until terminal.
       - content_draft  → POST /api/content/drafts (IG/LI only). Human approves via WhatsApp.
       - dm_campaign    → POST /api/dm/run (IG/LI only, dry_run default true).
    3. Record outcome in SQLite.
    """
    logger.info("[orchestrator] execute_slot %s (%s/%s)", slot["id"], slot["agent"], slot["kind"])
    db.mark_slot(slot["id"], status="dispatching",
                 dispatched_at=datetime.utcnow().isoformat())

    cc: ControlCentreClient | None = None
    client: SocialAgentClient | None = None
    try:
        cc = ControlCentreClient()
        cc.ensure_running(slot["agent"])

        client = SocialAgentClient(slot["agent"])
        kind = slot["kind"]

        if kind == "engagement":
            outcome = _run_engagement(client, slot)
        elif kind == "content_draft":
            outcome = _run_content_draft(client, slot, plan_date)
        elif kind == "dm_campaign":
            outcome = _run_dm_campaign(client, slot)
        else:  # caught earlier in _validate_plan, but belt & braces
            raise ValueError(f"unknown slot kind: {kind}")

        db.mark_slot(slot["id"], status=outcome.get("status", "completed"),
                     agent_session_id=outcome.get("agent_session_id"),
                     outcome=outcome,
                     finished_at=datetime.utcnow().isoformat())
        logger.info("[orchestrator] slot %s done: %s", slot["id"], outcome.get("status"))
        return outcome

    except Exception as e:
        logger.exception("[orchestrator] slot %s failed", slot["id"])
        db.mark_slot(slot["id"], status="failed", error=str(e),
                     finished_at=datetime.utcnow().isoformat())
        return {"status": "failed", "error": str(e)}
    finally:
        if client:
            client.close()
        if cc:
            cc.close()


def _run_engagement(client: SocialAgentClient, slot: dict) -> dict:
    params: dict[str, Any] = dict(slot.get("session_params") or {})
    mode = params.pop("mode")
    duration = int(params.get("duration", 30))
    response = client.start_session(
        mode=mode,
        seed=params.get("seed"),
        duration=duration,
        headless=bool(params.get("headless", True)),
        niche=params.get("niche"),
        location=params.get("location"),
    )
    session_id = response.get("id")
    if not session_id:
        return {"status": "failed", "error": f"no session id in response: {response!r}"}

    final = client.poll_until_done(session_id, duration_minutes=duration)
    return {
        "status": final.get("status", "unknown"),
        "agent_session_id": session_id,
        "likes": final.get("likes"),
        "comments": final.get("comments"),
        "follows": final.get("follows"),
        "story_views": final.get("story_views"),
        "video_watches": final.get("video_watches"),
        "posts_engaged": final.get("posts_engaged"),
        "videos_engaged": final.get("videos_engaged"),
        "error": final.get("error"),
    }


def _run_content_draft(client: SocialAgentClient, slot: dict, plan_date: str) -> dict:
    """Kick off a content draft. Does NOT wait for human WhatsApp approval —
    the agent's existing pipeline handles that out-of-band. We just record
    that the draft request was accepted."""
    params = slot.get("content_params") or {}
    topic = params.get("topic") or "(unspecified topic)"
    description = params.get("description") or topic
    whatsapp_jid = params.get("whatsapp_jid")  # falls back to env in the agent

    response = client.start_content_draft(description=description,
                                          whatsapp_jid=whatsapp_jid)
    draft_id = response.get("id")
    status = response.get("status", "drafting")
    db.record_content_draft(
        slot_id=slot["id"], date=plan_date, agent=slot["agent"],
        topic=topic, description=description, draft_id=draft_id, status=status,
    )
    return {
        "status": "draft_sent",  # terminal from the orchestrator's POV
        "agent_session_id": draft_id,
        "agent_status": status,
        "topic": topic,
    }


def _run_dm_campaign(client: SocialAgentClient, slot: dict) -> dict:
    params = slot.get("dm_params") or {}
    response = client.start_dm_run(
        dry_run=bool(params.get("dry_run", True)),
        cap=params.get("cap"),
        headless=bool(params.get("headless", True)),
    )
    # The agent's DM run is fire-and-track-separately; we return immediately.
    return {
        "status": "dm_run_started",
        "dry_run": response.get("dry_run"),
        "cap": response.get("cap"),
    }


# ── digest (feeds back into tomorrow's plan) ─────────────────────────────

def digest_results(days: int = 7) -> dict:
    """Summarise the last N days of slot_runs for the planner's context."""
    runs = db.recent_slot_runs(days=days)
    by_agent: dict[str, dict[str, Any]] = {}
    for r in runs:
        a = r["agent"]
        bucket = by_agent.setdefault(a, {
            "runs": 0, "completed": 0, "blocked": 0, "failed": 0, "stopped": 0,
            "total_likes": 0, "total_comments": 0, "total_follows": 0,
            "recent": [],
        })
        bucket["runs"] += 1
        status = (r.get("status") or "").lower()
        if status in bucket:
            bucket[status] += 1
        outcome = r.get("outcome") or {}
        for metric in ("likes", "comments", "follows"):
            val = outcome.get(metric)
            if isinstance(val, (int, float)):
                bucket[f"total_{metric}"] += int(val)
        if len(bucket["recent"]) < 5:
            bucket["recent"].append({
                "date": r["date"], "kind": r["kind"],
                "start_at": r["start_at"], "status": r["status"],
                "error": r.get("error"),
            })
    return {
        "window_days": days,
        "recent_draft_topics": db.recent_draft_topics(days=14),
        "by_agent": by_agent,
    }
