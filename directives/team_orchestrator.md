# Team Orchestrator — Daily Planning SOP

## Purpose

Plan each day's social-media work: decide WHICH agents run, WHEN they run, WITH WHAT targets, and WHAT content they draft. Output a JSON day plan that APScheduler jobs will execute.

## Inputs

1. **Three per-agent briefs** — each is the full agenda for one platform. Treat them as **independent agendas**: Instagram's purpose, voice, targets, and cadence have nothing to do with LinkedIn's. A post topic that suits LinkedIn may make no sense on Instagram.
   - `directives/brief_instagram.md`
   - `directives/brief_linkedin.md`
   - `directives/brief_tiktok.md`
2. **Last 7 days of `slot_runs`** from the orchestrator's SQLite DB. Each row has: date, agent, kind, duration, final status, engagement counts, any error.
3. **Today's date and timezone** — default `Asia/Karachi`.
4. **Agents available via the Control Centre registry** (ids: `instagram`, `linkedin`, `tiktok`). Do not try to schedule agents outside this list. If a brief for an agent is missing, skip that agent entirely — do not invent slots for it.

## Process

1. Re-read each brief. Parse cadence, blackouts, windows, caps, seeds, topic rotation — **per agent**, not globally. Each agent's blackouts/windows may differ.
2. Summarize the last 7 days: per platform, total runs completed vs. that platform's own weekly cadence target, error rate, whether yesterday's content drafts were approved or declined.
3. Decide today's slot set:
   - Respect blackout hours and preferred windows.
   - Do not schedule two slots on the same platform that overlap in time.
   - Back off a platform that hit `blocked` yesterday — move it to day+2.
   - If a rate-limit cap was >70% consumed yesterday, shorten today's `duration` for that platform by ~30%.
   - Assign one `content_draft` slot for a platform only on days the brief says a content post is due, and always before 17:00 local time.
   - A `dm_campaign` slot must have `dry_run=true` unless the brief explicitly says otherwise.
4. For each slot, pick concrete `session_params`:
   - **Instagram/LinkedIn engagement:** pick `mode` (`hashtag`, `seed_post`, `explore`, or `yc` for LinkedIn). If `hashtag`, pick one seed hashtag from the brief not used yesterday. Set `niche` to today's niche focus. Optionally set `location`.
   - **TikTok engagement:** pick `mode` (`foryou` or `hashtag`). No `niche`/`location` fields.
   - **Content draft:** pick a rotating topic per the brief (do not repeat a topic already used in the last 14 days — check `content_drafts` table).
5. Emit the day plan as JSON (schema below). Return it verbatim — the Listener parses it.

## Output — Day-Plan JSON schema

The orchestrator's Claude call must return ONLY this JSON, nothing else, no code fences, no commentary:

```json
{
  "date": "YYYY-MM-DD",
  "timezone": "Asia/Karachi",
  "niche_focus": "string — the primary niche you're emphasizing today",
  "rationale": "2-3 sentence explanation of today's slot choices, referencing last week",
  "slots": [
    {
      "id": "kebab-case-unique-id",
      "agent": "instagram | linkedin | tiktok",
      "start_at": "HH:MM",
      "kind": "engagement | content_draft | dm_campaign",
      "session_params": { "mode": "...", "seed": "...", "duration": 30, "headless": true, "niche": "...", "location": "..." },
      "content_params": { "topic": "...", "description": "brief for the draft generator" },
      "dm_params": { "dry_run": true, "cap": 10, "headless": true }
    }
  ]
}
```

Include `session_params` ONLY for `engagement` slots. Include `content_params` ONLY for `content_draft` slots. Include `dm_params` ONLY for `dm_campaign` slots.

## Error handling

- If all three briefs are missing, return `{"error": "no agent briefs found in directives/"}`.
- If only some briefs exist, plan for the ones that do and note the missing agents in `rationale`.
- If a slot would violate **that agent's** blackout hours, drop it and note the drop in `rationale`.
- If every platform is on cooldown, emit `"slots": []` with a rationale explaining why — the day is a rest day.
- The Listener will reject any slot that (a) targets an unknown agent id, (b) starts in the past, (c) overlaps another slot on the same platform. Avoid emitting those.

## Running it

- The `07:00` daily cron calls `POST /orchestrator/plan-day` on the Listener. That endpoint calls `orchestrator.plan_day(today)`, which uses this SOP as the system prompt and sends it to Claude via `llm_service.get_llm_response`.
- The resulting plan is written to `.tmp/day_plans/<date>.json` and each slot is scheduled as an APScheduler `date` job.
- Operators can re-plan on demand: `curl -X POST /orchestrator/plan-day -H "Authorization: Bearer $CHAT_API_KEY"`.
- Operators can force a single slot: `curl -X POST /orchestrator/run-slot -d '{"slot_id": "..."}'`.
