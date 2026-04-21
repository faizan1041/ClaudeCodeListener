"""
Chat Webhook API - Listens for messages from WhatsApp, Slack, or any channel
and responds via Claude Code CLI.

Features:
- Quick responses for simple messages (sync)
- Async task processing for complex requests with webhook callbacks
- API key authentication on all endpoints

Local dev: python chat_webhook.py
"""
import os
import json
import logging
import threading
import uuid
from datetime import datetime
from typing import Optional

import httpx
from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv

from pathlib import Path

# Load .env from the repo root (parent of execution/) and OVERRIDE any
# pre-existing shell env vars. Otherwise a stale `LLM_BACKEND=ollama`
# exported in the launching shell silently wins over the .env toggle.
_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=_ENV_PATH, override=True)

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)s | %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger(__name__)

# FastAPI app
web_app = FastAPI(title="Chat Listener", description="Routes messages to Claude Code CLI")

# Security
security = HTTPBearer(auto_error=False)
API_KEY = os.getenv("CHAT_API_KEY")

# In-memory task storage (could use Redis for production)
tasks = {}


# ============== Authentication ==============

def verify_api_key(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Verify API key from Authorization header."""
    if not API_KEY:
        # If no API key configured, allow all requests (dev mode)
        return True

    if not credentials:
        raise HTTPException(status_code=401, detail="Missing API key")

    if credentials.credentials != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")

    return True


# ============== Message Classification ==============

def classify_message(message: str) -> str:
    """
    Classify message as 'simple' or 'complex'.

    Simple: Greetings, short questions, quick responses
    Complex: Code requests, analysis, multi-step tasks
    """
    simple_patterns = ["hi", "hello", "hey", "thanks", "thank you", "ok", "okay", "yes", "no", "bye", "goodbye"]
    complex_keywords = ["build", "create", "implement", "code", "fix", "analyze", "write", "debug", "refactor",
                       "deploy", "test", "review", "explain", "generate", "develop", "design", "architect"]

    msg_lower = message.lower().strip()

    # Simple if it's a greeting or very short
    if msg_lower in simple_patterns:
        return "simple"

    if len(message) < 50:
        # Short message, but check for complex keywords
        if not any(kw in msg_lower for kw in complex_keywords):
            return "simple"

    # Complex if it contains code keywords
    if any(kw in msg_lower for kw in complex_keywords):
        return "complex"

    # Default to simple for unknown patterns
    return "simple"


# ============== Async Task Processing ==============

def run_async_task(task_id: str, message: str, callback_url: Optional[str], system_prompt: Optional[str] = None, resume_session: Optional[str] = None):
    """Run a task asynchronously and notify via callback when done."""
    from llm_service import get_llm_response

    logger.info(f"Starting async task {task_id}" + (f" (resuming {resume_session})" if resume_session else ""))
    tasks[task_id]["status"] = "processing"
    if "logs" not in tasks[task_id]:
        tasks[task_id]["logs"] = []

    def log_callback(log_entry: str):
        """Capture log entries as they arrive."""
        tasks[task_id]["logs"].append({
            "time": datetime.now().strftime("%H:%M:%S"),
            "message": log_entry
        })
        # Keep only last 50 log entries
        if len(tasks[task_id]["logs"]) > 50:
            tasks[task_id]["logs"] = tasks[task_id]["logs"][-50:]

    try:
        response, session_id = get_llm_response(
            message,
            system_prompt=system_prompt,
            log_callback=log_callback,
            resume_session=resume_session
        )
        tasks[task_id]["status"] = "completed"
        tasks[task_id]["response"] = response
        tasks[task_id]["session_id"] = session_id
        logger.info(f"Task {task_id} completed (session: {session_id})")

        # Notify via callback webhook if provided
        if callback_url:
            try:
                httpx.post(
                    callback_url,
                    json={
                        "task_id": task_id,
                        "status": "completed",
                        "response": response
                    },
                    timeout=30
                )
                logger.info(f"Callback sent to {callback_url}")
            except Exception as e:
                logger.error(f"Failed to send callback: {e}")

    except Exception as e:
        tasks[task_id]["status"] = "failed"
        tasks[task_id]["error"] = str(e)
        logger.error(f"Task {task_id} failed: {e}")

        if callback_url:
            try:
                httpx.post(
                    callback_url,
                    json={
                        "task_id": task_id,
                        "status": "failed",
                        "error": str(e)
                    },
                    timeout=30
                )
            except Exception as cb_error:
                logger.error(f"Failed to send error callback: {cb_error}")


def log_request_response(endpoint: str, payload: dict, response: dict):
    """Log incoming request and outgoing response."""
    print("\n" + "="*60)
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {endpoint}")
    print("-"*60)
    print(f"INPUT:  {json.dumps(payload, indent=2)}")
    print("-"*60)
    print(f"OUTPUT: {json.dumps(response, indent=2)}")
    print("="*60 + "\n")


# ============== Message Handlers ==============

def handle_slack_message(payload: dict) -> dict:
    """Process incoming Slack message and return response."""
    from llm_service import get_llm_response

    # Handle Slack URL verification challenge
    if payload.get("type") == "url_verification":
        return {"challenge": payload.get("challenge")}

    # Handle actual messages
    event = payload.get("event", {})

    # Ignore bot messages to prevent loops
    if event.get("bot_id") or event.get("subtype") == "bot_message":
        return {"status": "ignored", "reason": "bot message"}

    message_text = event.get("text", "")
    channel = event.get("channel")
    user = event.get("user")

    if not message_text:
        return {"status": "ignored", "reason": "empty message"}

    # Get response from Claude Code
    llm_response, _ = get_llm_response(message_text)

    # Send response back to Slack
    slack_token = os.getenv("SLACK_BOT_TOKEN")
    if slack_token and channel:
        httpx.post(
            "https://slack.com/api/chat.postMessage",
            headers={"Authorization": f"Bearer {slack_token}"},
            json={
                "channel": channel,
                "text": llm_response,
                "thread_ts": event.get("ts")  # Reply in thread
            }
        )

    return {
        "status": "success",
        "user": user,
        "response": llm_response
    }


def handle_whatsapp_message(payload: dict) -> dict:
    """Process incoming WhatsApp message (via Twilio or Meta) and return response."""
    from llm_service import get_llm_response

    # Meta WhatsApp Business API format
    if "entry" in payload:
        return _handle_meta_whatsapp(payload)

    # Twilio WhatsApp format
    if "Body" in payload:
        return _handle_twilio_whatsapp(payload)

    return {"status": "ignored", "reason": "unknown format"}


def _handle_meta_whatsapp(payload: dict) -> dict:
    """Handle Meta WhatsApp Business API webhook."""
    from llm_service import get_llm_response

    entries = payload.get("entry", [])

    for entry in entries:
        changes = entry.get("changes", [])
        for change in changes:
            value = change.get("value", {})
            messages = value.get("messages", [])

            for msg in messages:
                if msg.get("type") == "text":
                    message_text = msg.get("text", {}).get("body", "")
                    sender = msg.get("from")

                    if message_text:
                        llm_response, _ = get_llm_response(message_text)

                        # Send response via Meta API
                        _send_meta_whatsapp_reply(sender, llm_response)

                        return {
                            "status": "success",
                            "sender": sender,
                            "response": llm_response
                        }

    return {"status": "ignored", "reason": "no text messages"}


def _send_meta_whatsapp_reply(to: str, message: str):
    """Send reply via Meta WhatsApp Business API."""
    phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
    access_token = os.getenv("WHATSAPP_ACCESS_TOKEN")

    if not phone_number_id or not access_token:
        return

    httpx.post(
        f"https://graph.facebook.com/v18.0/{phone_number_id}/messages",
        headers={"Authorization": f"Bearer {access_token}"},
        json={
            "messaging_product": "whatsapp",
            "to": to,
            "type": "text",
            "text": {"body": message}
        }
    )


def _handle_twilio_whatsapp(payload: dict) -> dict:
    """Handle Twilio WhatsApp webhook."""
    from llm_service import get_llm_response

    message_text = payload.get("Body", "")
    sender = payload.get("From", "")

    if not message_text:
        return {"status": "ignored", "reason": "empty message"}

    llm_response, _ = get_llm_response(message_text)

    # For Twilio, we return TwiML response
    return {
        "status": "success",
        "sender": sender,
        "response": llm_response,
        "twiml": f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{llm_response}</Message></Response>'
    }


def handle_generic_message(payload: dict) -> dict:
    """Handle generic webhook messages."""
    from llm_service import get_llm_response

    # Try common message field names
    message_text = (
        payload.get("message") or
        payload.get("text") or
        payload.get("content") or
        payload.get("body") or
        ""
    )

    if not message_text:
        return {"status": "error", "reason": "no message found in payload"}

    llm_response, _ = get_llm_response(message_text)

    return {
        "status": "success",
        "response": llm_response
    }


# ============== API Endpoints ==============

@web_app.get("/")
async def health():
    """Health check endpoint."""
    return {"status": "ok", "service": "chat-listener"}


@web_app.get("/webhook")
async def webhook_verify(request: Request):
    """Handle webhook verification (used by Meta/WhatsApp)."""
    params = dict(request.query_params)

    # Meta webhook verification
    if params.get("hub.mode") == "subscribe":
        verify_token = os.getenv("WEBHOOK_VERIFY_TOKEN", "verify_token")
        if params.get("hub.verify_token") == verify_token:
            return Response(content=params.get("hub.challenge", ""), media_type="text/plain")

    return {"status": "verification required"}


@web_app.post("/webhook/slack")
async def slack_webhook(request: Request, _: bool = Depends(verify_api_key)):
    """Handle Slack Events API webhooks."""
    payload = await request.json()

    # Allow URL verification without auth (Slack needs this during setup)
    if payload.get("type") == "url_verification":
        return {"challenge": payload.get("challenge")}

    result = handle_slack_message(payload)
    log_request_response("POST /webhook/slack", payload, result)
    return result


@web_app.post("/webhook/whatsapp")
async def whatsapp_webhook(request: Request, _: bool = Depends(verify_api_key)):
    """Handle WhatsApp webhooks (Meta or Twilio)."""
    content_type = request.headers.get("content-type", "")

    if "application/json" in content_type:
        payload = await request.json()
    else:
        # Twilio sends form data
        form = await request.form()
        payload = dict(form)

    result = handle_whatsapp_message(payload)
    log_request_response("POST /webhook/whatsapp", payload, result)

    # Return TwiML for Twilio
    if result.get("twiml"):
        return Response(content=result["twiml"], media_type="application/xml")

    return result


@web_app.post("/webhook")
@web_app.post("/webhook/generic")
async def generic_webhook(request: Request, _: bool = Depends(verify_api_key)):
    """Handle generic webhooks from any source."""
    payload = await request.json()
    result = handle_generic_message(payload)
    log_request_response("POST /webhook/generic", payload, result)
    return result


@web_app.post("/chat")
async def direct_chat(request: Request, _: bool = Depends(verify_api_key)):
    """
    Direct chat endpoint - send a message, get Claude Code response.

    For simple messages: Returns immediately with response.
    For complex messages: Returns task_id and processes async.

    Request body:
        - message: The message to process (required)
        - system_prompt: Optional system prompt
        - callback_url: URL to POST results to when async task completes
        - force_async: Force async processing even for simple messages

    Response (sync):
        {"status": "success", "response": "..."}

    Response (async):
        {"status": "processing", "task_id": "..."}
    """
    from llm_service import get_llm_response

    payload = await request.json()
    message = payload.get("message", "")
    system_prompt = payload.get("system_prompt")
    callback_url = payload.get("callback_url")
    force_async = payload.get("force_async", False)

    if not message:
        result = {"status": "error", "reason": "message is required"}
        log_request_response("POST /chat", payload, result)
        return result

    # Classify message
    message_type = classify_message(message)

    # Handle async for complex messages or if forced
    if message_type == "complex" or force_async:
        task_id = str(uuid.uuid4())
        tasks[task_id] = {
            "status": "queued",
            "message": message,
            "created_at": datetime.now().isoformat()
        }

        # Start background thread
        thread = threading.Thread(
            target=run_async_task,
            args=(task_id, message, callback_url, system_prompt)
        )
        thread.start()

        result = {
            "status": "processing",
            "task_id": task_id,
            "message_type": message_type
        }
        log_request_response("POST /chat", payload, result)
        return result

    # Handle sync for simple messages
    response_text, session_id = get_llm_response(message, system_prompt=system_prompt)

    result = {
        "status": "success",
        "response": response_text,
        "session_id": session_id,
        "message_type": message_type
    }
    log_request_response("POST /chat", payload, result)
    return result


@web_app.get("/task/{task_id}")
async def get_task_status(task_id: str, _: bool = Depends(verify_api_key)):
    """
    Check the status of an async task.

    Response:
        - status: "queued" | "processing" | "completed" | "failed"
        - response: The result (if completed)
        - error: Error message (if failed)
        - logs: Recent activity logs
        - session_id: Claude session ID (for continuing conversation)
    """
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")

    task = tasks[task_id]
    return {
        "task_id": task_id,
        "status": task["status"],
        "response": task.get("response"),
        "error": task.get("error"),
        "logs": task.get("logs", []),
        "session_id": task.get("session_id"),
        "created_at": task.get("created_at")
    }


@web_app.post("/task/{task_id}/continue")
async def continue_task(task_id: str, request: Request, _: bool = Depends(verify_api_key)):
    """
    Continue a conversation with additional input.

    Use this when Claude asked a question and you want to respond.

    Request body:
        - message: Your response to continue the conversation

    Response:
        {"status": "processing", "task_id": "..."}
    """
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")

    task = tasks[task_id]
    session_id = task.get("session_id")

    if not session_id:
        raise HTTPException(status_code=400, detail="No session to continue (task has no session_id)")

    payload = await request.json()
    message = payload.get("message", "")

    if not message:
        raise HTTPException(status_code=400, detail="message is required")

    # Update task for continuation
    tasks[task_id]["status"] = "processing"
    tasks[task_id]["logs"].append({
        "time": datetime.now().strftime("%H:%M:%S"),
        "message": f"📝 User: {message[:100]}..."
    })

    # Start background thread to continue the session
    thread = threading.Thread(
        target=run_async_task,
        args=(task_id, message, None, None, session_id)
    )
    thread.start()

    return {
        "status": "processing",
        "task_id": task_id,
        "message": "Continuing conversation..."
    }


@web_app.get("/tasks")
async def list_tasks(_: bool = Depends(verify_api_key)):
    """List all tasks (for debugging)."""
    return {
        "tasks": [
            {
                "task_id": tid,
                "status": t["status"],
                "created_at": t.get("created_at")
            }
            for tid, t in tasks.items()
        ]
    }


# ============== Orchestrator (team-lead) mode ==============
#
# Enabled when ORCHESTRATOR_ENABLED=1. Endpoints under /orchestrator/* plan the
# day across the social agents (Instagram :8421, LinkedIn :8424, TikTok :8423),
# schedule APScheduler jobs, and dispatch each slot via the Control Centre.
# See directives/team_orchestrator.md for the SOP and directives/team_brief.md
# for the brand/niche/cadence configuration.

ORCHESTRATOR_ENABLED = os.getenv("ORCHESTRATOR_ENABLED", "0") == "1"


@web_app.on_event("startup")
def _boot_orchestrator():
    if not ORCHESTRATOR_ENABLED:
        logger.info("Orchestrator mode disabled (set ORCHESTRATOR_ENABLED=1 to enable)")
        return
    try:
        from scheduler import start_scheduler
        start_scheduler()
        logger.info("Orchestrator mode enabled and scheduler started")
    except Exception as e:
        logger.exception("Failed to start orchestrator scheduler: %s", e)


@web_app.on_event("shutdown")
def _shutdown_orchestrator():
    if not ORCHESTRATOR_ENABLED:
        return
    try:
        from scheduler import shutdown_scheduler
        shutdown_scheduler()
    except Exception as e:
        logger.warning("Scheduler shutdown error: %s", e)


def _require_orchestrator():
    if not ORCHESTRATOR_ENABLED:
        raise HTTPException(
            status_code=503,
            detail="Orchestrator mode disabled. Set ORCHESTRATOR_ENABLED=1 to enable.",
        )


@web_app.post("/orchestrator/plan-day")
async def orchestrator_plan_day(request: Request, _: bool = Depends(verify_api_key)):
    """Generate (or regenerate) a day plan and schedule its slots.

    Query params:
        dry_run=1  — return the plan without persisting or scheduling.
        date=YYYY-MM-DD — plan a specific date (default: today in ORCHESTRATOR_TIMEZONE).
    """
    _require_orchestrator()
    params = dict(request.query_params)
    dry_run = params.get("dry_run") in ("1", "true", "True")
    target_date = params.get("date")

    from orchestrator import plan_day, schedule_plan
    from scheduler import get_scheduler

    try:
        plan = plan_day(target_date=target_date, dry_run=dry_run)
    except Exception as e:
        logger.exception("plan_day failed")
        raise HTTPException(status_code=500, detail=f"plan_day failed: {e}")

    scheduled: list[str] = []
    if not dry_run:
        sched = get_scheduler()
        if sched is None:
            raise HTTPException(status_code=500, detail="Scheduler not running")
        try:
            scheduled = schedule_plan(sched, plan)
        except Exception as e:
            logger.exception("schedule_plan failed")
            raise HTTPException(status_code=500, detail=f"schedule_plan failed: {e}")

    return {"plan": plan, "scheduled_jobs": scheduled, "dry_run": dry_run}


@web_app.get("/orchestrator/plan/{date}")
async def orchestrator_get_plan(date: str, _: bool = Depends(verify_api_key)):
    """Return the persisted day plan for a given date (YYYY-MM-DD)."""
    _require_orchestrator()
    import db
    plan = db.load_day_plan(date)
    if not plan:
        raise HTTPException(status_code=404, detail=f"No plan found for {date}")
    return plan


@web_app.get("/orchestrator/runs")
async def orchestrator_runs(request: Request, _: bool = Depends(verify_api_key)):
    """List slot runs for a given date (query: ?date=YYYY-MM-DD, default today)."""
    _require_orchestrator()
    import db
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(os.getenv("ORCHESTRATOR_TIMEZONE", "Asia/Karachi"))
    date = request.query_params.get("date") or datetime.now(tz).date().isoformat()
    return {"date": date, "runs": db.slots_for_date(date)}


@web_app.post("/orchestrator/run-slot")
async def orchestrator_run_slot(request: Request, _: bool = Depends(verify_api_key)):
    """Manually dispatch a single slot NOW by slot_id, bypassing its scheduled time.

    Body: {"slot_id": "ig-morning"}
    """
    _require_orchestrator()
    payload = await request.json()
    slot_id = (payload or {}).get("slot_id")
    if not slot_id:
        raise HTTPException(status_code=400, detail="slot_id is required")

    import db
    from orchestrator import execute_slot

    stored = db.get_slot(slot_id)
    if not stored:
        raise HTTPException(status_code=404, detail=f"slot {slot_id} not found")

    slot = {
        "id": stored["slot_id"],
        "agent": stored["agent"],
        "kind": stored["kind"],
        "start_at": stored["start_at"],
        **(stored.get("params") or {}),
    }

    # Fire in a background thread so the HTTP call returns quickly — engagement
    # runs can take 30+ minutes.
    thread = threading.Thread(
        target=execute_slot, args=(slot, stored["date"]), daemon=True,
    )
    thread.start()
    return {"status": "dispatched", "slot_id": slot_id}


# ============== Local Development ==============

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8001"))
    print("\n" + "="*60)
    print("Chat Webhook Server")
    print("="*60)
    print(f"Port: {port}")
    if API_KEY:
        print(f"Auth: API key required (set via CHAT_API_KEY)")
    else:
        print("Auth: DISABLED (no CHAT_API_KEY set)")
    print("="*60 + "\n")
    uvicorn.run(web_app, host="0.0.0.0", port=port)
