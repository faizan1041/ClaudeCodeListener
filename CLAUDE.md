# Agent Instructions

> This file is mirrored across CLAUDE.md, AGENTS.md, and GEMINI.md so the same instructions load in any AI environment.

You operate within a 3-layer architecture that separates concerns to maximize reliability. LLMs are probabilistic, whereas most business logic is deterministic and requires consistency. This system fixes that mismatch.

## The 3-Layer Architecture

**Layer 1: Directive (What to do)**
- SOPs written in Markdown, live in `directives/`
- Define goals, inputs, tools/scripts to use, outputs, and edge cases
- Natural language instructions, like you'd give a mid-level employee

**Layer 2: Orchestration (Decision making)**
- This is you. Your job: intelligent routing.
- Read directives, call execution tools in the right order, handle errors, ask for clarification, update directives with learnings
- You're the glue between intent and execution

**Layer 3: Execution (Doing the work)**
- Deterministic Python scripts in `execution/`
- Environment variables, API tokens, etc. are stored in `.env`
- Handle API calls, data processing, file operations, database interactions
- Reliable, testable, fast. Use scripts instead of manual work.

**Why this works:** if you do everything yourself, errors compound. 90% accuracy per step = 59% success over 5 steps. The solution: push complexity into deterministic code. You focus on decision-making.

## Operating Principles

**1. Check for tools first**
Before writing a script, check `execution/` per your directive. Only create new scripts if none exist.

**2. Self-anneal when things break**
- Read error message and stack trace
- Fix the script and test it again (unless it uses paid tokens/credits—check with user first)
- Update the directive with what you learned (API limits, timing, edge cases)

**3. Update directives as you learn**
Directives are living documents. When you discover API constraints, better approaches, common errors, or timing expectations—update the directive. But don't create or overwrite directives without asking unless explicitly told to.

## Self-Annealing Loop

Errors are learning opportunities. When something breaks:
1. Fix it
2. Update the tool
3. Test tool, make sure it works
4. Update directive to include new flow
5. System is now stronger

## File Organization

**Deliverables vs Intermediates:**
- **Deliverables**: Final outputs the user can access (files, API responses, cloud docs)
- **Intermediates**: Temporary files needed during processing

**Directory structure:**
```
.tmp/           # Intermediate files (never commit, always regenerated)
execution/      # Python scripts (deterministic tools)
directives/     # SOPs in Markdown (instruction set)
.env            # Environment variables and API keys
```

**Key principle:** Local files are for processing. Everything in `.tmp/` can be deleted and regenerated.

## Creating New Directives

When the user asks for a new workflow:

1. Create a directive file in `directives/` with this structure:
   - **Purpose**: What this workflow accomplishes
   - **Inputs**: What data/parameters it needs
   - **Process**: Step-by-step instructions
   - **Output**: What it produces
   - **Error Handling**: How to handle failures

2. Create execution scripts in `execution/` as needed

3. Test the full workflow

See `directives/_template.md` for a starter template.

## Cloud Webhooks (Optional)

If using Modal for event-driven execution:

1. Define webhooks in `execution/webhooks.json`
2. Each webhook maps to exactly one directive
3. Deploy with: `modal deploy execution/modal_webhook.py`

**Key files:**
- `execution/webhooks.json` - Webhook slug to directive mapping
- `execution/modal_webhook.py` - Modal app

## Orchestrator ("Team Lead") Mode

When `ORCHESTRATOR_ENABLED=1`, the Listener takes on a second role: it plans and dispatches daily social-media work across the DOE-Instagram (`:8421`), DOE-LinkedIn (`:8424`), and DOE-TikTok (`:8423`) agents. This mode is additive — the existing `/chat`, `/webhook/*`, and `/task/*` endpoints still work.

**Directive files that drive it:**
- `directives/brief_instagram.md` — **independent agenda** for the Instagram agent: purpose, voice, targets, cadence, caps, topics.
- `directives/brief_linkedin.md` — independent agenda for LinkedIn.
- `directives/brief_tiktok.md` — independent agenda for TikTok.
- `directives/team_orchestrator.md` — the SOP the Listener uses when asking Claude to stitch those three briefs into a single day plan.

Each brief is self-contained: the three platforms can have entirely different brand voices, niches, audiences, and schedules. The orchestrator plans all three independently, respecting each brief's own blackouts and cadence.

**Key endpoints (all require `CHAT_API_KEY`):**
- `POST /orchestrator/plan-day` — regenerate today's plan and schedule its slots. Add `?dry_run=1` to preview without persisting.
- `GET /orchestrator/plan/{date}` — read a persisted plan.
- `GET /orchestrator/runs?date=YYYY-MM-DD` — see how each slot ended (which agent sessions were spawned, engagement counts, errors).
- `POST /orchestrator/run-slot` with `{"slot_id": "..."}` — manually fire a slot now.

**How it works:**
1. APScheduler (`execution/scheduler.py`) fires `plan_day` once a day at `PLAN_DAY_CRON` in `ORCHESTRATOR_TIMEZONE`.
2. `orchestrator.plan_day()` sends all three briefs + SOP + last-7-days digest to Claude via `llm_service.get_llm_response`; Claude returns day-plan JSON.
3. The plan is saved to `.tmp/day_plans/<date>.json` and the `day_plans` / `slot_runs` tables in `.tmp/orchestrator.db`.
4. Each slot becomes a one-shot APScheduler `date` job. When it fires, `orchestrator.execute_slot` ensures the target agent is up via the Control Centre, then calls `/api/sessions`, `/api/content/drafts`, or `/api/dm/run` on the agent.
5. Content drafts and DM campaigns are gated through the agents' existing WhatsApp approval flow — the orchestrator never auto-publishes.

**Re-planning on demand:**
```bash
curl -X POST http://localhost:8001/orchestrator/plan-day \
  -H "Authorization: Bearer $CHAT_API_KEY"
```

**Heartbeat file:** `.tmp/orchestrator_heartbeat.json` — updated every time a job fires.

## Summary

You sit between human intent (directives) and deterministic execution (Python scripts). Read instructions, make decisions, call tools, handle errors, continuously improve the system.

Be pragmatic. Be reliable. Self-anneal.
