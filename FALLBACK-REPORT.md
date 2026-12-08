# Fallback-backend investigation for Our Studio v2 — report

Date: 2026-12-06, probes run 23:32–23:40 PKT (18:32–18:40 UTC).
Investigator: subagent (parent task 2026-12-06 23:29 PKT). No v2 code modified.
Harness: `/tmp/probe_space.py` (Python `gradio_client` 2.7.2, real anonymous
submissions from this VM). Logs: `/tmp/probe-logs/*.log`. Configs: `/tmp/cfg-*.json`.
Harness quirk found: the VM's `NO_PROXY` list contains bracketed IPv6 entries
that crash httpx URL parsing (`Invalid port: ':1]'`); probes only work with
`NO_PROXY=localhost,127.0.0.1`. Keep that in mind for future tests.

## VERDICT (read this first)

**No working fallback exists tonight.** While LTX-2.5 is exhausted, every other
free video Space is exhausted too, because the allowance is shared per network
(IP) across ALL Hugging Face ZeroGPU spaces — it is not per-Space. Switching
Spaces does not buy a single extra second. The same is true of every other
free no-login route found: each caps usage per IP per day.

**True per-person unlimited is NOT achievable this way.** Every free route
found caps per IP/day (HF ZeroGPU, Pixelbin 3/day, Upsampler 1/day, Giz.ai
5/day). There is no public, no-key, no-login video API with no cap — video
costs minutes of GPU time per few seconds of output, and an open uncapped
endpoint would be drained within hours. The site can honestly promise: no
login, no credits, no card, no payment, and the app itself imposes no limit.
It cannot honestly promise "UNLIMITED videos per day, no counting, no 24-hour
wait" — that is Hassan's 23:32 PKT demand, and no free backend can carry it.
Putting "unlimited" on the site would be a false promise. The one legitimate
lever that raises the allowance is a free Hugging Face account (no card) —
but it requires login, which breaks Hassan's no-login rule for the app. That
is a decision for Hassan, not something to implement silently.

## 1. Live quota state (re-read tonight — the old 08:22 figure is STALE)

LTX-2.5 probe, 23:32 PKT Dec 6, 3 s 512x512 beat, anonymous:

> `AppError('You have exceeded your ZeroGPU quota (120s requested vs. 36s left). Try again in 11:27:25. Authenticate with a Hugging Face token for more quota')`

- 36 GPU-s left; the job's reservation is 120 GPU-s (not the 36 GPU-s of
  measured cost — the Space reserves 120 s per job at admission).
- "Try again in 11:27:25" from 23:32 PKT = **~10:59 PKT Dec 7**, NOT 08:22.
  The window is rolling, not a fixed daily reset: the 08:22 figure from this
  morning is stale. README.md lines 42/184 ("resets ~08:22 PKT Dec 7") and
  PUBLISHING-PLAN.md line 186 need correcting to "read the live 'Try again
  in…' message; do not quote a fixed time" (LESSONS-LEARNED #1).
- Arithmetic check: 10 beats were admitted today. At a 120 s reservation each
  that is ~1200 s of budget + 36 s left ≈ a ~1236 s/day/network allowance.
  Treat that as a rough measured range, not a fixed fact (LESSON #9).

## 2. The decisive test: other ZeroGPU spaces are exhausted too

| Space | Probe (PKT) | Result (verbatim) |
|---|---|---|
| Lightricks/LTX-2.5 (`/run`) | 23:32 | `You have exceeded your ZeroGPU quota (120s requested vs. 36s left). Try again in 11:27:25.` |
| Lightricks/LTX-2-3 (`/generate_video`) | 23:33 (retry after a transient ReadTimeout) | `You have exceeded your ZeroGPU runs limit. Authenticate with a Hugging Face token for more quota` |
| zai-org/CogVideoX-5B-Space (`/generate`) | 23:33 | First attempt: `ReadTimeout` (inconclusive — same transient seen once on LTX-2-3). **Retry could not run: the exec approval timed out at 23:33 PKT and the notice says not to retry without approval. The retry still needs approval.** Two independent spaces already prove the point; a third would only confirm it. |

Two different quota wordings (GPU-seconds on LTX-2.5, runs-limit on LTX-2-3)
on two different Spaces minutes apart = one shared per-network ZeroGPU pool.
A fallback to another ZeroGPU Space helps only when the pool is NOT exhausted
(different model/quality, or one Space down) — it adds zero allowance when it is.

## 3. Hardware scan: no dedicated-GPU free video Space exists

Scanned 1,246 video spaces via the HF API; checked hardware for the top 60 by
likes (gradio/docker SDK, likes >= 20). Findings:

- Every usable free video Space runs on ZeroGPU (`zero-a10g`): LTX-2.5,
  LTX-2-3, LTX-video-distilled, CogVideoX-5B, Wan2.2-Animate-ZEROGPU,
  Wan2.2 I2V Lightning, LTX-2 audio-to-video, Upsampler LTX-2.5, LTX 2.5 Turbo.
- The only non-ZeroGPU video spaces found run on `cpu-basic` (CPU-only):
  PR-Puppet-Sora, Wan2.2-S2V, Open-Sora, Hunyuan-Large, CogVideoX-Fun-5b,
  SkyReels-V2, video-face-swap. CPU video generation is unusable (hours per
  clip, if it runs at all).
- Wan-AI/Wan2.1 (official, 2,192 likes) is currently RUNTIME_ERROR (down).
- Low-like spaces (< 20) were not individually checked; they are unlikely to
  be reliable backends (often paused, sleeping, or login-gated).

## 4. Non-HF free options (verified, not trusted from marketing)

- **Pollinations.ai — anonymous video is DEAD.** Its own current APIDOCS.md
  (fetched 2026-12-06) says every image/text/audio/video model needs "your
  own API key" from enter.pollinations.ai, starting with free Quest credits;
  an independent check dated 2026-11-29 agrees: "No anonymous/no-key
  generation — every generation endpoint requires an API key." The old
  anonymous 1-req/15-s tier is gone. Not a fallback.
- **PromptSpace** — a web proxy into the same HF ZeroGPU Spaces (Wan 2.1,
  LTX, CogVideoX). Same exhausted pool. Useless as a fallback.
- **Pixelbin.io** — browser web tool, 3 generations/IP/day, 5 s 720p, native
  audio, no watermark, Kling 2.6 / LTX-2 backends. Real but (a) browser-only,
  no API — it cannot be an automatic backend without driving its web UI,
  which is fragile and likely against its terms; (b) still capped per IP.
- **Upsampler** — browser-only, 1/IP/day, 480p 5 s, silent. Same objections.
- **Giz.ai guest mode** — browser-only, 5/day, 480p, guest watermark.
- **Magic Hour / HiAPI** — real APIs with free credits, but both require
  signup + API key (login), and the credit is tiny (HiAPI: $0.10 ≈ one 6 s
  clip). Breaks the no-login rule; not unlimited.
- **HF Inference API / serverless** — needs an HF token (login). Same objection.
- **Google Colab free GPU** — needs a Google account and interactive use;
  cannot be called as an API from a visitor's browser. Not viable.
- General rule (two independent write-ups, Sep–Nov 2026): no company that
  builds video models offers a free no-key video API; the moment an endpoint
  can be called from code it needs a key and is metered.

## 5. Ranked fallback list (for when quota is AVAILABLE — none helps tonight)

1. **Lightricks/LTX-2-3** — newest LTX, same family as 2.5, likely has audio
   (LTX-2 family is audio-video; untested). API: `generate_video`,
   params `[image=None, prompt, duration=3.0, enhance=False, seed=10,
   randomize=True, height=512, width=512]` (defaults are 1536x1024 — must
   force 512x512). Use as first fallback when 2.5 is down/sleeping but the
   pool has allowance. Same pool when exhausted.
2. **zai-org/CogVideoX-5B-Space** — official CogVideoX 5B. API: `generate`,
   params `[prompt, image=None, video=None, strength=0.8, seed=-1,
   super_res=False, frame_interp=False]`. Fixed ~6 s 720x480, **silent** (no
   audio). Beats would need trimming to 3 s and the app's ambient-sound
   promise breaks for these beats. Use only as a silent-video fallback.
3. **Lightricks/ltx-video-distilled** — older LTX, fast. API: `text_to_video`,
   params `[prompt, neg_prompt, image_n=None, video_n=None, height=512,
   width=704, task='text-to-video', duration=2, frames=9, seed=42,
   randomize=True, cfg=1, improve_texture=True]`. No audio. Last resort.
4. **Not recommended as automatic backends:** Pixelbin / Upsampler / Giz.ai
   (browser-only, per-IP caps, no API). Manual use only, and only a few
   clips/day each.
5. **Not viable:** Pollinations (key required now), HF Inference API (token),
   Colab (login), any paid API (card).

Audio note: only the LTX family gives ambient sound. Wan/CogVideoX are
silent. Any non-LTX fallback means silent beats unless the app adds sound
another way (and dubbing/TTS is forbidden by LESSON #12).

## 6. Concrete integration plan for v2 (do not implement until approved)

1. In `static/generate.js`, add a backends registry:
   `[{id:'ltx25', origin:'https://lightricks-ltx-2-5.hf.space', api:'/run',
   build: p => [p, null, 512, 512, 3.0, 42, 'conv', false, false, false],
   audio:true}, {id:'ltx23', ...}, {id:'cogvideox', ..., audio:false,
   fixedDuration:6, fixedSize:[720,480]}, {id:'ltx-distilled', ..., audio:false}]`
2. `generateBeat` tries backends in order; on `isQuotaError` it moves to the
   next backend once each (same shared pool, so this only helps when a Space
   is down or erroring, not when the pool is exhausted — log that honestly).
3. CogVideoX beats: trim the 6 s output to the beat's 3 s in the stitch step
   and mark the beat `silent:true` in the job record so the UI can say so.
4. Quota UX: when all backends return quota errors, park the beat and show
   the Space's own live "Try again in…" text from the error — never a fixed
   clock time, never a "beats per day" number (LESSONS #1, #9). Do not label
   the site "unlimited".
5. Correct README.md (08:22 stale; "resets ~08:22" → rolling live reading)
   and the "10–20 s scene per day" style claims if the site is to promise
   anything per-day at all.
6. Optional, needs Hassan's decision: a free HF account (no card) raises the
   ZeroGPU allowance — but requires login. Do not build this in silently.

## 7. What is still open

- CogVideoX retry (one probe) — blocked: exec approval timed out 23:33 PKT;
  retry only if the parent/user asks.
- LTX-2-3 audio: untested (no successful generation observed — pool
  exhausted). Verify with a real generation after the pool refills.
- LTX-distilled: not probed (same ZeroGPU pool; a probe would be rejected
  the same way — low value tonight).
- The 09:30 PKT Dec 7 check cron still stands, but note the live retry time
  is now ~10:59 PKT Dec 7, not 08:22 — the check may find the pool still
  empty and should re-read the live message rather than assume a reset.
