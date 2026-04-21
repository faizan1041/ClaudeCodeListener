# Instagram Brief

> Self-contained agenda for the DOE-Instagram agent. The orchestrator re-reads
> this file every time it plans a day. Edit freely — no code changes required.
>
> Instagram's role on this team: **visual storytelling, community building,
> direct outreach to founders/creators who post about their work.**

---

## Purpose

Why this Instagram account exists. One sentence.

> Example: "Build a following of indie SaaS founders who'll become trial users of our workflow-automation product."

_(Replace with your actual purpose.)_

## Brand

- **Handle:** @yourhandle
- **Brand name:** `<YOUR BRAND>`
- **Brand voice:** practical, visual-first, builder-to-builder. No emoji spam. No "entrepreneurial hustle" clichés.
- **Never post about:** politics, crypto prices, competitor bashing.

## Target audience

1. **Persona A** — e.g., indie SaaS founders shipping solo. Want proof-of-work posts, not motivation.
2. **Persona B** — e.g., small agency owners looking for tools to upsell to clients.

_(Replace with the 1–3 personas that actually matter for Instagram specifically.)_

---

## Cadence (per week)

| Activity | Count | Typical duration |
|----------|-------|------------------|
| Engagement runs (like/comment/follow) | 5 | 30–45 min |
| Content drafts (text-cards via WhatsApp approval) | 2 | — |
| DM campaigns | 1 | — |

## Daily time windows (Asia/Karachi)

- **Blackout:** 00:00–08:00, 22:30–23:59
- **Preferred engagement windows:** 10:00–12:00, 16:00–18:30
- **Content drafts:** schedule before 17:00 so humans have time to approve on WhatsApp.

## Rate-limit caps (per day)

- 150 likes, 30 comments, 25 follows, 80 story views.
- If yesterday's run used >70% of any cap → shorten today's duration by ~30%.

---

## Engagement targets

### Hashtag seeds
```
#indiehackers  #saasfounder  #buildinpublic  #bootstrapped  #aiagents
```
_(Rotate through these. Don't repeat the same hashtag two days running.)_

### Seed posts / profiles
- `@levelsio`
- `@marc_louvion`
- `@danielvassallo`

_(Used when `mode=seed_post`.)_

### Locations (optional)
`Karachi`, `Lahore`, `Dubai` — used when we want to bias engagement toward a geography.

### Mode rotation
- `hashtag` — most days (3x/week)
- `seed_post` — 1x/week
- `explore` — 1x/week

---

## Content drafts

Two content drafts per week. Rotate through these topics; don't repeat a topic within 14 days (the orchestrator enforces this against `content_drafts` DB table).

1. "Build-vs-buy" decision frameworks for internal AI tools
2. Workflow-automation war stories
3. Before/after metrics from a real automation we shipped
4. Tools we've replaced and why
5. "What we'd have done differently" retrospectives

For each, the orchestrator passes `{topic, description}` to `POST /api/content/drafts` on the Instagram agent. The description should specify: format (text-card), voice (builder-to-builder), length cap (short), and any "avoid" rules (no emoji, no hype).

## DM campaigns

One DM campaign per week. Always starts in dry-run mode.

- **Who to target:** 1k–50k followers, recent posts about building/launching, not recruiters/agencies.
- **Opener rules:** one specific compliment on a recent post + one question about their stack. Max 2 sentences. No "hey 👋".
- **Daily cap per run:** 10 DMs. `dry_run=true` until a human explicitly flips it.

---

## Feedback loop (what to do tomorrow based on today)

- `status=blocked` from Instagram yesterday → skip Instagram today; try again day after.
- <5 engagements/hour yesterday → try a different `mode` or hashtag today.
- Content draft declined on WhatsApp → pick a different topic today; note the decline reason in the next planner prompt.
- Rate-limit cap >70% yesterday → shorten today's duration by ~30%.
