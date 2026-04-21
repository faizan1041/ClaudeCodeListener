"""APScheduler bootstrap for the orchestrator.

One fixed job: `plan_day` at PLAN_DAY_CRON (default 0 7 * * *) in
ORCHESTRATOR_TIMEZONE (default Asia/Karachi). After planning, each slot is
registered as a one-shot `date` job via orchestrator.schedule_plan.

Heartbeat file: `.tmp/orchestrator_heartbeat.json` — updated on every job fire.
Pattern mirrored from DOE-LinkedIn/execution/scheduler.py so ops can verify
the scheduler is alive with `cat .tmp/orchestrator_heartbeat.json`.

Call `start_scheduler()` from chat_webhook.py's startup hook (guarded by
ORCHESTRATOR_ENABLED=1). Returns the BackgroundScheduler so callers can
inspect jobs or shut it down.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

# Keep sibling imports working whether we're launched as a module or via
# uvicorn's "execution.chat_webhook:web_app" form.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import orchestrator  # noqa: E402

logger = logging.getLogger(__name__)

BASE_DIR = _HERE.parent
HEARTBEAT_PATH = BASE_DIR / ".tmp" / "orchestrator_heartbeat.json"
HEARTBEAT_PATH.parent.mkdir(parents=True, exist_ok=True)

DEFAULT_CRON = os.getenv("PLAN_DAY_CRON", "0 7 * * *")
DEFAULT_TZ = os.getenv("ORCHESTRATOR_TIMEZONE", "Asia/Karachi")

_scheduler: BackgroundScheduler | None = None


def _heartbeat(job: str, status: str, detail: dict | None = None) -> None:
    data: dict = {}
    if HEARTBEAT_PATH.exists():
        try:
            data = json.loads(HEARTBEAT_PATH.read_text())
        except Exception:
            data = {}
    data[job] = {
        "status": status,
        "at": datetime.now().isoformat(timespec="seconds"),
        "detail": detail or {},
    }
    HEARTBEAT_PATH.write_text(json.dumps(data, indent=2))


# ── the daily planning job ────────────────────────────────────────────────

def job_plan_day() -> None:
    logger.info("[scheduler] job_plan_day firing")
    try:
        plan = orchestrator.plan_day()
        if _scheduler is not None:
            orchestrator.schedule_plan(_scheduler, plan)
        _heartbeat("plan_day", "ok", {
            "date": plan.get("date"),
            "slots": len(plan.get("slots", [])),
        })
    except Exception as e:
        traceback.print_exc()
        _heartbeat("plan_day", "failed", {"error": str(e)})


# ── lifecycle ─────────────────────────────────────────────────────────────

def start_scheduler(*, plan_today_if_missing: bool = True) -> BackgroundScheduler:
    """Start the background scheduler. Idempotent."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        logger.info("[scheduler] already running")
        return _scheduler

    tz = ZoneInfo(DEFAULT_TZ)
    sched = BackgroundScheduler(timezone=tz)
    sched.add_job(
        job_plan_day,
        CronTrigger.from_crontab(DEFAULT_CRON, timezone=tz),
        id="plan_day",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    sched.start()
    _scheduler = sched
    logger.info("[scheduler] started; plan_day cron = %s (tz=%s)", DEFAULT_CRON, DEFAULT_TZ)

    # Reload today's existing plan (if any) and register its slot jobs.
    _reload_existing_plan(sched)

    # If there's no plan for today yet, kick one off shortly after startup.
    if plan_today_if_missing:
        _maybe_kickoff_today(sched, tz)

    return sched


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
    _scheduler = None


def get_scheduler() -> BackgroundScheduler | None:
    return _scheduler


def _reload_existing_plan(sched: BackgroundScheduler) -> None:
    """Re-register scheduled jobs after a process restart."""
    import db
    today = datetime.now(ZoneInfo(DEFAULT_TZ)).date().isoformat()
    plan = db.load_day_plan(today)
    if not plan:
        logger.info("[scheduler] no existing plan for %s", today)
        return
    try:
        registered = orchestrator.schedule_plan(sched, plan)
        logger.info("[scheduler] re-registered %d slot(s) from saved plan",
                    len(registered))
    except Exception as e:
        logger.exception("[scheduler] failed to re-register saved plan: %s", e)


def _maybe_kickoff_today(sched: BackgroundScheduler, tz: ZoneInfo) -> None:
    import db
    today = datetime.now(tz).date().isoformat()
    if db.load_day_plan(today):
        return  # plan already exists — nothing to do
    # Stagger by a few seconds so uvicorn finishes startup first.
    from datetime import timedelta as _td
    run_at = datetime.now(tz) + _td(seconds=10)
    sched.add_job(job_plan_day, "date", run_date=run_at,
                  id="kickoff-plan-day", replace_existing=True)
    logger.info("[scheduler] kickoff plan_day queued for %s", run_at.isoformat())


# ── standalone entry point ───────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    from apscheduler.schedulers.blocking import BlockingScheduler

    tz = ZoneInfo(DEFAULT_TZ)
    sched = BlockingScheduler(timezone=tz)
    sched.add_job(job_plan_day, CronTrigger.from_crontab(DEFAULT_CRON, timezone=tz),
                  id="plan_day", replace_existing=True)
    # Point orchestrator.schedule_plan at this blocking scheduler too.
    _scheduler_local = sched
    globals()["_scheduler"] = sched  # so job_plan_day picks it up
    print(f"[scheduler] blocking mode; plan_day = {DEFAULT_CRON} ({DEFAULT_TZ}). Ctrl+C to exit.")
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        print("[scheduler] shutdown")
