"""SQLite persistence for the orchestrator.

Tables
------
- day_plans       : one row per planned day (raw plan JSON + metadata)
- slot_runs       : one row per dispatched slot (status, agent session id, outcome)
- content_drafts  : one row per content-draft slot (tracks which topics have been used)

The DB lives at `.tmp/orchestrator.db` and is created on first import.
Uses only the stdlib `sqlite3` module — no new dependency.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / ".tmp" / "orchestrator.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def _cur():
    with _lock:
        conn = _connect()
        try:
            yield conn.cursor()
        finally:
            conn.close()


def init_db() -> None:
    with _cur() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS day_plans (
                date         TEXT PRIMARY KEY,
                timezone     TEXT NOT NULL,
                niche_focus  TEXT,
                rationale    TEXT,
                plan_json    TEXT NOT NULL,
                created_at   TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS slot_runs (
                slot_id          TEXT PRIMARY KEY,
                date             TEXT NOT NULL,
                agent            TEXT NOT NULL,
                kind             TEXT NOT NULL,
                start_at         TEXT NOT NULL,
                params_json      TEXT NOT NULL,
                status           TEXT NOT NULL,
                agent_session_id TEXT,
                outcome_json     TEXT,
                error            TEXT,
                dispatched_at    TEXT,
                finished_at      TEXT,
                FOREIGN KEY (date) REFERENCES day_plans(date)
            );

            CREATE INDEX IF NOT EXISTS idx_slot_runs_date ON slot_runs(date);
            CREATE INDEX IF NOT EXISTS idx_slot_runs_agent_date ON slot_runs(agent, date);

            CREATE TABLE IF NOT EXISTS content_drafts (
                slot_id       TEXT PRIMARY KEY,
                date          TEXT NOT NULL,
                agent         TEXT NOT NULL,
                topic         TEXT NOT NULL,
                description   TEXT NOT NULL,
                draft_id      TEXT,
                status        TEXT NOT NULL,
                created_at    TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_content_drafts_topic ON content_drafts(topic);
            """
        )


# ── day plans ────────────────────────────────────────────────────────────

def save_day_plan(plan: dict) -> None:
    with _cur() as c:
        c.execute(
            "INSERT OR REPLACE INTO day_plans(date, timezone, niche_focus, rationale, plan_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                plan["date"],
                plan.get("timezone", "Asia/Karachi"),
                plan.get("niche_focus"),
                plan.get("rationale"),
                json.dumps(plan),
                datetime.now(timezone.utc).isoformat(),
            ),
        )


def load_day_plan(date: str) -> dict | None:
    with _cur() as c:
        row = c.execute("SELECT plan_json FROM day_plans WHERE date = ?", (date,)).fetchone()
    return json.loads(row["plan_json"]) if row else None


def list_day_plans(limit: int = 14) -> list[dict]:
    with _cur() as c:
        rows = c.execute(
            "SELECT date, niche_focus, rationale, created_at FROM day_plans "
            "ORDER BY date DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


# ── slot runs ────────────────────────────────────────────────────────────

def upsert_slot(slot: dict, date: str) -> None:
    params: dict[str, Any] = {}
    for k in ("session_params", "content_params", "dm_params"):
        if k in slot:
            params[k] = slot[k]
    with _cur() as c:
        c.execute(
            "INSERT OR REPLACE INTO slot_runs("
            " slot_id, date, agent, kind, start_at, params_json, status, "
            " agent_session_id, outcome_json, error, dispatched_at, finished_at) "
            "VALUES (?, ?, ?, ?, ?, ?, "
            " COALESCE((SELECT status FROM slot_runs WHERE slot_id = ?), 'scheduled'), "
            " (SELECT agent_session_id FROM slot_runs WHERE slot_id = ?), "
            " (SELECT outcome_json FROM slot_runs WHERE slot_id = ?), "
            " (SELECT error FROM slot_runs WHERE slot_id = ?), "
            " (SELECT dispatched_at FROM slot_runs WHERE slot_id = ?), "
            " (SELECT finished_at FROM slot_runs WHERE slot_id = ?))",
            (
                slot["id"], date, slot["agent"], slot["kind"], slot["start_at"],
                json.dumps(params),
                slot["id"], slot["id"], slot["id"], slot["id"], slot["id"], slot["id"],
            ),
        )


def mark_slot(slot_id: str, *, status: str, agent_session_id: str | None = None,
              outcome: dict | None = None, error: str | None = None,
              dispatched_at: str | None = None, finished_at: str | None = None) -> None:
    sets = ["status = ?"]
    args: list[Any] = [status]
    if agent_session_id is not None:
        sets.append("agent_session_id = ?"); args.append(agent_session_id)
    if outcome is not None:
        sets.append("outcome_json = ?"); args.append(json.dumps(outcome))
    if error is not None:
        sets.append("error = ?"); args.append(error)
    if dispatched_at is not None:
        sets.append("dispatched_at = ?"); args.append(dispatched_at)
    if finished_at is not None:
        sets.append("finished_at = ?"); args.append(finished_at)
    args.append(slot_id)
    with _cur() as c:
        c.execute(f"UPDATE slot_runs SET {', '.join(sets)} WHERE slot_id = ?", args)


def get_slot(slot_id: str) -> dict | None:
    with _cur() as c:
        row = c.execute("SELECT * FROM slot_runs WHERE slot_id = ?", (slot_id,)).fetchone()
    return _row_to_slot(row) if row else None


def slots_for_date(date: str) -> list[dict]:
    with _cur() as c:
        rows = c.execute(
            "SELECT * FROM slot_runs WHERE date = ? ORDER BY start_at", (date,)
        ).fetchall()
    return [_row_to_slot(r) for r in rows]


def recent_slot_runs(days: int = 7) -> list[dict]:
    """Return every slot_run whose date is within the last N days (inclusive of today)."""
    today = datetime.now().date()
    cutoff = (today - timedelta(days=days - 1)).isoformat()
    with _cur() as c:
        rows = c.execute(
            "SELECT * FROM slot_runs WHERE date >= ? ORDER BY date, start_at", (cutoff,)
        ).fetchall()
    return [_row_to_slot(r) for r in rows]


def _row_to_slot(row: sqlite3.Row) -> dict:
    d = dict(row)
    try:
        d["params"] = json.loads(d.pop("params_json") or "{}")
    except Exception:
        d["params"] = {}
    try:
        d["outcome"] = json.loads(d.pop("outcome_json") or "null")
    except Exception:
        d["outcome"] = None
    return d


# ── content drafts ──────────────────────────────────────────────────────

def record_content_draft(slot_id: str, date: str, agent: str, topic: str,
                         description: str, draft_id: str | None, status: str) -> None:
    with _cur() as c:
        c.execute(
            "INSERT OR REPLACE INTO content_drafts"
            "(slot_id, date, agent, topic, description, draft_id, status, created_at)"
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (slot_id, date, agent, topic, description, draft_id, status,
             datetime.now(timezone.utc).isoformat()),
        )


def recent_draft_topics(days: int = 14) -> list[str]:
    cutoff = (datetime.now().date() - timedelta(days=days - 1)).isoformat()
    with _cur() as c:
        rows = c.execute(
            "SELECT DISTINCT topic FROM content_drafts WHERE date >= ? ORDER BY date DESC",
            (cutoff,),
        ).fetchall()
    return [r["topic"] for r in rows]


# Initialise on import so importing code always has tables ready.
init_db()
