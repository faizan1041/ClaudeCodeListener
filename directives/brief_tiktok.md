# TikTok Brief

> Self-contained agenda for the DOE-TikTok agent. The orchestrator re-reads
> this file every time it plans a day. Edit freely — no code changes required.
>
> TikTok's role on this team: **top-of-funnel discovery via engagement — likes,
> follows, video watches on the For You feed and specific hashtags. No content
> posting, no DMs (the TikTok agent doesn't support those).**

---

## Purpose

Why this TikTok account exists. One sentence.

> Example: "Surface our brand in the algorithm for the founder/builder community by systematically engaging with adjacent creators."

_(Replace with your actual purpose.)_

## Brand context (for the planner's awareness)

- **Handle:** @yourhandle
- **Brand name:** `<YOUR BRAND>`
- **TikTok doesn't use `niche` or `location` params** (the agent's `SessionRequest` only accepts `mode`, `seed`, `duration`, `headless`). These fields exist in the brief only so the planner has context when picking hashtags.

---

## Cadence (per week)

| Activity | Count | Typical duration |
|----------|-------|------------------|
| Engagement runs | 5 | 30 min |

No content drafts. No DM campaigns. (Agent doesn't support them.)

## Daily time windows (Asia/Karachi)

- **Blackout:** 00:00–09:00, 23:00–23:59
- **Preferred engagement window:** 18:00–21:00 (evening is when TikTok watch-time peaks)

## Rate-limit caps (per day)

- 200 likes, 20 comments, 15 follows.
- If yesterday's run used >70% of any cap → shorten today's duration by ~30%.

---

## Engagement targets

### Hashtag seeds
```
#aitools  #buildinpublic  #foundertok  #saas  #techtok  #startup
```

### Mode rotation
- `foryou` — 3x/week (algorithmic discovery)
- `hashtag` — 2x/week (rotate through seeds above)
- `seed_video` — 0x/week by default; enable if you have specific creators you want to mirror-engage with

### Seed videos (optional)
Only needed when using `mode=seed_video`. Format: full TikTok video URLs.
- `https://www.tiktok.com/@creator/video/...`
- `https://www.tiktok.com/@creator/video/...`

---

## Feedback loop

- `status=blocked` yesterday → skip TikTok today; try again day after.
- Watch/engagement ratio <30% on a given hashtag → drop that hashtag from the rotation for a week.
- Low follow-back rate → stay on `foryou` mode more; `hashtag` mode tends to hit saturated communities.
