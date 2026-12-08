# Our Studio — Publishing Plan (public website only)

**Date:** 2026-12-06 · **Status:** research only — nothing published, no accounts
created, nothing paid. This plan is ready to execute once the app is fully
verified (the 15–20 s Scene 1 test video is still pending at the time of
writing).

**Play Store: dropped for now — it needs a $25 one-time developer account
fee + a card, which Hassan does not have.**

## 1. The goal, exactly

One **public link** (a normal website address) that Hassan posts in a group
(Facebook, WhatsApp, anywhere). Anyone who taps it opens the app in their
phone or computer browser and can make a 15–30 second video right away.
No install, no login, no credits, no app store.

That means the plan has exactly one deliverable: a **stable public URL**.

---

## 2. The two hard truths (read before anything else)

### Truth 1 — the free GPU quota is shared by EVERYONE (the biggest blocker)

The app today calls the Hugging Face LTX-2.5 Space **anonymously, from the
server**. Hugging Face's own docs
(`huggingface.co/docs/hub/spaces-api-endpoints`, checked Dec 2026) say:

> "When you authenticate with your token, your account's GPU quota is
> consumed. **Unauthenticated requests use a shared pool with stricter
> limits.**"

Anonymous quota is **2 GPU-minutes per day**. Because the *server* makes the
calls, that 2 minutes is **one shared pool for all visitors together** —
roughly **one 15–20 s scene per day for the whole world**, not per person.
The moment the link is shared in a group and a few people try it, everyone
after the first will see "quota finished, try tomorrow". The link will look
broken even though nothing is broken.

**Options (Hassan must pick one before publishing):**

| # | Model | What changes | Cost | Downside |
|---|-------|--------------|------|----------|
| A | **Shared queue (as-is)** | Nothing. First-come-first-served; UI says honestly when the day's free quota is gone. | $0 | Only ~1 scene/day for all users. Fine for a small group, useless for a big one. |
| B | **Each visitor spends their own quota** | The *visitor's browser* calls LTX-2.5 directly (JavaScript Gradio client) instead of the server; the server only stitches. Each visitor then gets their own 2 min/day, no login. | $0 | Real rework (~1–2 days): browser-side generation + uploading beats to the server for stitching. Stitching stays server-side (FFmpeg). |
| C | **Visitors sign in (free HF account)** | Each visitor logs in with a free Hugging Face account → 5 min/day each. | $0 | Breaks the "no login" promise. |
| D | **HF PRO** | Server authenticates with a PRO token → 40 min/day. | $9/month, needs a card | Not available — Hassan has no card. |

**Recommendation:** publish with **A first** (it is what exists today, and it
is honest), and treat **B as the real fix** if the group likes the app and
the queue becomes the complaint. Do not publish expecting B's behaviour
from A's architecture.

### Truth 2 — every free host without a card sleeps when idle

There is **no** $0, no-card host that keeps a server awake forever. All of
them sleep after some idle time and wake when a visitor arrives (first visit
after sleep waits ~30–60 s). The fix is a free uptime monitor that pings
the site every 5 minutes, so it never counts as idle (details in §4).

---

## 3. Hosting options (free, verified Dec 2026)

The app needs: a long-running Python (FastAPI) server + FFmpeg + outbound
HTTPS calls to Hugging Face. Static-only hosts cannot run it.

| Host | Free tier (verified) | Sleeps? | FFmpeg? | Card? | Verdict |
|------|----------------------|---------|---------|-------|---------|
| **Render** ✅ recommended | Free web service: **750 instance-hours/month** per workspace, 512 MB RAM, ~0.1 CPU; no card required (render.com docs + Render's own 2026 comparison article). 750 h covers **one service running 24/7** (a month is ~744 h). 500 build minutes/month. | Yes — spins down after **15 min** without traffic; wakes in ~1 min. | Yes — deploy as a **Docker** web service and `apt-get install ffmpeg` in the Dockerfile (standard, proven pattern). | **No** | **Best $0 fit.** The sleep is fully fixed with a free pinger (§4). |
| **Railway** (backup) | Free plan: **$5 of usage every month, no card** (railway.com changelog, 4 Dec 2026 — raised from $1). 1 project, 3 services, 1 vCPU / 0.5 GB per service, no custom domain. | Yes — sleeps when idle. | Yes — Dockerfile, same as Render. | **No** | Usable backup, but $5 of metered usage is borderline for 24/7 (a 0.5 GB service alone is ~$5/month before CPU), so it can run out mid-month and stop until next month. Less predictable than Render's 750 hours. |
| **Fly.io** | Free plan relaunched 23 Nov 2026: **$1 one-time credit, no card, expires in 7 days**; **$5/month only after adding a card** (docs.fly.io/about/free-plan). Exceeding $5 auto-moves you to pay-as-you-go and bills the *whole* month from $0. | Machines can auto-stop; no sleep problem if kept running — but the credit is the problem. | Yes — Docker Machines. | Needed for the $5/month | **Not viable without a card.** $1 lasts ~7 days. Skip. |
| **Hugging Face Spaces** (alternative home) | Free account in good standing (verified email, account older than 30 days) can host **Static Spaces (free for everyone) + up to 2 Gradio Spaces on ZeroGPU**. Docker/Gradio on CPU needs **PRO $9/month**. ZeroGPU quotas: anonymous 2 min/day, free account 5 min/day, PRO 40 min/day (HF Spaces docs). Spaces sleep after **48 h** without a visitor and wake on visit. Disk 50 GB, **not persistent**. | Yes — after 48 h idle (longest idle window of any free host). | Only in a Docker Space (needs PRO). A Gradio Space has no FFmpeg and no FastAPI — the app would need a **rewrite of the UI as Gradio** (~1 day) and stitching would have to move elsewhere. | **No** (for Static + ZeroGPU Gradio) | Best *audience* (HF users discover it), but the rewrite + no FFmpeg make it the second choice. Revisit if Render ever fails. |
| Oracle / Google / AWS free tiers | Genuinely always-on free VMs exist (e.g. Oracle Always Free) | No sleep | Yes | **Card required at signup** | Out — Hassan has no card. |

**Other free pieces (optional, later):** the *frontend alone* could live on
Cloudflare Pages / Netlify / GitHub Pages (free static hosting, never
sleeps), but the backend must still live on Render/Railway, so this split
only helps if the site gets very busy. Not needed for step 1.

---

## 4. Recommended path: Render (free) + free uptime pinger

This gives a **stable public link for $0, no card, no login anywhere**.

### Step 1 — code changes in the app (~half a day of work)

1. **Listen on all interfaces + the host's port.** Today the app binds
   `127.0.0.1:8123` (local only). Change to `0.0.0.0:$PORT`
   (Render sets the `PORT` env var; default to 8123 locally).
2. **Add a `Dockerfile`** in `our-studio/`:
   `python:3.12-slim` → `apt-get install ffmpeg` → copy code →
   `pip install -r requirements.txt` → run uvicorn on `$PORT`.
   (Render's native Python runtime has no FFmpeg — Docker is the way.)
3. **Add a light `/health` endpoint** (returns `{"ok": true}`) for the
   pinger to hit. (The `/` page already returns 200; a tiny endpoint is
   cleaner.)
4. **Ephemeral disk:** Render's free tier has **no persistent disk** —
   jobs and finished videos vanish on restart/redeploy. So: tell users in
   the UI to **download their video right away**, and auto-delete files
   older than ~24 h. (Same is true on HF Spaces.)
5. **Public-use hardening** (a public link will be poked by strangers):
   - Per-IP daily cap on scenes (e.g. 1 scene/day per IP) + a visible
     fair queue, so one person cannot eat the whole day's quota.
   - Honest quota banner (already exists) — keep it.
   - "AI-generated" label on the page and on downloads (see §5), **not**
     burned into the video (Hassan's no-text-in-clips rule stays).
   - A **Report / flag** button on generated clips (lets users flag a bad
     or offensive result; also good practice for an AI app).
   - Remove local-machine references (paths, `127.0.0.1`) from the UI.
   - The VM's egress-proxy workaround in `engine.py` is a quirk of this
     machine — keep the code tolerant, don't hardcode the proxy.

### Step 2 — put the code on GitHub (free, ~30 min)

Render deploys from a git repo. Create a **free GitHub account** (no card)
and push `our-studio/` as a public repo. (A public repo is fine — the app
contains no secrets, no keys, no passwords.)

### Step 3 — deploy on Render (free, ~30 min)

1. Sign up at render.com with the GitHub account (free, **no card**).
2. New → Web Service → connect the repo → Runtime: **Docker** →
   Plan: **Free** → Deploy.
3. You get a public link like `https://our-studio-xxxx.onrender.com`.
   That is the link to share.

### Step 4 — keep it awake with a free pinger (~15 min)

**UptimeRobot, free plan** (verified on uptimerobot.com, Dec 2026):
**50 monitors, 5-minute checks, no credit card.** Create a free account,
add an HTTP(S) monitor for the Render URL. A check every 5 minutes counts
as traffic, so Render never sees 15 idle minutes and never sleeps — and
it stays inside the 750 free hours (which already cover 24/7 for one
service). Fallback if this ever stops working: let it sleep; the first
visitor after idle waits ~1 minute while it wakes.

### Step 5 — test like a stranger, then share

1. Open the public link in a fresh browser and on a phone. Create a
   scene, confirm a beat generates and the video downloads.
2. **Share:** just post the link in the group with one line, e.g.
   "Our Studio — apni 15–30 second ki film clip banao, free, no login:
   <link>". No install, no store, no account — it opens in the browser.
   Works on Android and iPhone browsers.

### Step 6 — "Google pe aana" (findable on Google — optional, later)

A public link is **not** automatically on Google. For that, add:
`<title>` + meta description, `sitemap.xml`, `robots.txt`, then submit the
site in **Google Search Console** (free, needs a Google account, no card).
Indexing takes days to weeks. The group link works immediately either way,
so this is optional polish, not a launch blocker.

---

## 5. Privacy / content items (small, do them before sharing)

- **Privacy policy page** — a short static page served by the app:
  the app collects no accounts and no personal data; prompts and videos
  are processed to generate the clip; generated videos are deleted
  automatically after ~24 h. (No login means there is almost nothing to
  declare — but the page must exist so the site looks trustworthy.)
- **Terms / fair-use note** — one short page: the tool is free, the daily
  free GPU quota is tiny, don't use it to make deceptive, hateful or
  sexual content, don't pretend AI clips are real footage.
- **"AI-generated" labelling** — every video the app makes is AI-generated.
  Label it on the web page and in the download, and in the group message
  when sharing. (This is also what honest AI apps are expected to do; the
  EU AI Act requires AI content to be disclosed as AI-generated.)
- **Report / flag button** — lets anyone flag an offensive generation
  (see step 1.5). Keep the reports visible to whoever runs the site.
- **Content rules in prompts** — the realism templates already refuse
  nothing, so add a simple prompt guard: refuse prompts asking for real
  people, sexual or graphically violent content. (The engine itself is a
  public HF Space with its own filters; this is a second, light layer.)

---

## 6. Order of work + rough effort

| # | Step | Effort |
|---|------|--------|
| 0 | **Finish verification first** — the 15–20 s Scene 1 video must exist and pass Hassan's realism check before anything is shared. | Waiting on quota reset (~10:53 PKT, 6 Dec) + ~30–60 min of generation |
| 1 | Code changes (§4 step 1) + Dockerfile + hardening | ~half a day |
| 2 | GitHub repo + Render deploy + first live test | ~1 hour |
| 3 | UptimeRobot pinger + privacy/terms pages + AI label + report button | ~half a day |
| 4 | Post the link in the group | 5 minutes |
| 5 | (Later, if the queue is the complaint) Rework to per-visitor browser-side generation (option B, §2) | ~1–2 days |
| 6 | (Optional, later) Google Search Console + sitemap for Google findability | ~1 hour + days of waiting |

**Total to first public link: about 1 day of work after verification.**

## 7. Decisions Hassan must make before publishing

1. **Quota model** — A (shared queue, as-is), B (per-visitor, more work) or
   C (visitors sign in to HF). Recommended: A now, B later if needed.
2. **App name + one-line description** — shown on the site and in the
   group message. ("Our Studio" is fine, or a film name.)
3. **Who owns the accounts** — GitHub + Render + UptimeRobot accounts are
   free and need no card; they can be made with Hassan's Gmail. Decide
   whose email holds them (they also receive the "site is down" alerts).
4. **Keep the Scene 1 preset?** — the app currently ships with a
   Crown of Ashen Stars preset. Keep it (it shows what the app does) or
   make the start page neutral.

## Sources (checked 6 Dec 2026)

- Hugging Face Spaces overview — free accounts: Static Spaces + up to 2
  ZeroGPU Gradio Spaces; Docker/Gradio on compute needs PRO $9/mo.
  `huggingface.co/docs/hub/spaces-overview`
- Hugging Face ZeroGPU docs — quotas: anonymous 2 min/day, free account
  5 min/day, PRO 40 min/day; reset 24 h after first use; "Unauthenticated
  requests use a shared pool with stricter limits."
  `huggingface.co/docs/hub/spaces-zerogpu` and
  `huggingface.co/docs/hub/spaces-api-endpoints`
- Render free tier — 750 instance hours/month, spins down after 15 min
  idle, ~1 min wake, no card; Docker deploys support `apt-get install
  ffmpeg`. `render.com/docs/free`, `render.com/articles/
  platforms-with-a-real-free-tier-for-developers-in-2026`
- Railway — Free plan $5/month usage, no card (changelog 4 Dec 2026);
  sleeps when idle; no custom domain on Free. `railway.com/changelog/
  2026-12-04-free-plan-5-dollars`
- Fly.io Free plan — $1 one-time credit, no card, 7 days; $5/month only
  with a card; overage auto-moves to pay-as-you-go. `docs.fly.io/about/
  free-plan`
- UptimeRobot free — 50 monitors, 5-minute checks, no credit card.
  `uptimerobot.com/pricing`
