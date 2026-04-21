# LinkedIn Brief

> Self-contained agenda for the DOE-LinkedIn agent. The orchestrator re-reads
> this file every time it plans a day. Edit freely — no code changes required.
>
> LinkedIn's role on this team: **B2B thought leadership, founder-to-founder
> networking, official publishing via the company page.**

---

## Purpose

Why this LinkedIn presence exists. One sentence.

> Example: "Position our company as the default choice for workflow-automation buying decisions at 10–50-person startups."

_(Replace with your actual purpose.)_

## Brand

- **Personal profile:** `<YOUR NAME>`, `<YOUR TITLE>` at `<YOUR COMPANY>`
- **Company page slug:** `<yourcompany>` (passed to the LinkedIn agent as `company_page_id` when publishing)
- **Brand voice:** sharp, opinionated, evidence-backed. Real numbers. Short paragraphs. No motivational posts. No "excited to share…".
- **Never post about:** office politics, generic career advice, hot takes outside our domain.

## Target audience

1. **Persona A** — e.g., VPs of Engineering at Series A–B startups evaluating AI tooling.
2. **Persona B** — e.g., agency owners selling AI services who need credible frameworks to share with clients.
3. **Persona C** — e.g., YC founders in relevant batches (pull with `mode=yc`).

_(Replace with who you're actually trying to reach on LinkedIn.)_

---

## Cadence (per week)

| Activity | Count | Typical duration |
|----------|-------|------------------|
| Engagement runs | 5 | 45–60 min |
| Content drafts (text-card / inspire) | 3 | — |
| DM/connection campaigns | 1 | — |

## Daily time windows (Asia/Karachi)

- **Blackout:** 00:00–08:00, 22:00–23:59
- **Preferred engagement windows:** 09:30–11:00, 14:00–16:00
- **Content drafts:** schedule before 17:00 so humans have time to approve on WhatsApp.

## Rate-limit caps (per day)

- 120 likes, 25 comments, 20 follows.
- Connection requests: 10/day (counted as "follows" in the agent's limiter).
- If yesterday's run used >70% of any cap → shorten today's duration by ~30%.

---

## Engagement targets

### Hashtag seeds
```
#AIEngineering  #MLOps  #IndieSaaS  #BuildInPublic  #B2BSaaS
```

### Seed posts / profiles
List specific LinkedIn post URLs or profile URLs you want the agent to mine comments/likes from.

- `https://www.linkedin.com/posts/...`
- `https://www.linkedin.com/in/...`

_(Used when `mode=seed_post`.)_

### YC mode
LinkedIn agent supports `mode=yc` (scrapes recent YC batches). Use 2x/week. No seed required.

### Mode rotation
- `yc` — 2x/week
- `hashtag` — 2x/week
- `seed_post` — 1x/week

---

## Content drafts

Three per week. Two paths:

**A. Original drafts** (`POST /api/content/drafts`) — topic from the rotation below. Published to the personal profile.

**B. Inspired drafts** (`POST /api/content/inspire`) — give a URL of a high-performing competitor/thought-leader post; the agent writes an original post inspired by it and publishes to the **company page**.

Use B at least once per week.

### Topic rotation (don't repeat a topic within 14 days)
1. Build-vs-buy frameworks for internal AI tools
2. Cost-of-LLM-tokens napkin math
3. Evals/observability patterns that caught real bugs
4. Workflow-automation war stories (short post-mortem)
5. Before/after metrics from a specific automation
6. Retrospectives: "what we'd have done differently"
7. Tools we've replaced and why

### Voice constraints
- Short paragraphs (≤3 lines each).
- Lead with a specific claim or number.
- No emoji, no "game-changer" language, no generic career advice.
- End with a question or a concrete framework the reader can apply.

## DM / connection campaigns

One per week. Always starts in dry-run mode.

- **Who to target:** job title matches Persona A/B/C above; company size 10–500; active in the last 30 days.
- **Opener rules:** one specific reference to a recent post + a crisp introduction. No pitch on first touch. Max 2 sentences.
- **Daily cap per run:** 8 DMs. `dry_run=true` by default.

---

## Feedback loop

- `status=blocked` yesterday → skip LinkedIn today; try again day after.
- Connection acceptance rate <15% last week → switch from `yc` mode to `hashtag` mode for a few days.
- Content draft declined on WhatsApp → pick a different topic today; note the reason in the next planner prompt.
- A published post underperformed (by your own definition) → flag it in the next prompt so the planner can avoid that topic/format for a while.
