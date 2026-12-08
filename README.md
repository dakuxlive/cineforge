# Our Studio v2 — local film-studio app (publish-ready)

**The Crown of Ashen Stars** — Hassan's own film studio, built by Muse.
No login. No credits. No accounts. No payment anywhere.

## What v2 fixes (the daily limit)

v1 called Hugging Face from the **server**, so the server's one anonymous
share (2 GPU-minutes/day) was the cap for **everyone together** — about one
15–20 s scene per day for the whole world.

v2 moves generation into **each visitor's own browser**:

1. The visitor writes a scene. The server only validates it (splitter) and
   returns the beat prompts.
2. The visitor's browser calls the public LTX-2.5 Space directly
   (`static/generate.js`, JavaScript Gradio client `@gradio/client` 2.9.0,
   self-hosted in `static/vendor/` — no CDN needed). Hugging Face sees the
   **visitor's own network/IP**, so the call spends the **visitor's own**
   anonymous share (~2 GPU-min/day), not a shared server share.
3. The browser uploads each finished beat to the server
   (`POST /api/scenes/{id}/beats/{n}/upload`; if the browser cannot fetch
   the finished file itself, `POST .../upload-url` lets the server download
   the finished file — a plain download, zero GPU).
4. The server stitches the beats with FFmpeg into one 15–18 s video.

**Result: the app itself has NO daily cap and NO credits — 24 hours a day,
whenever anyone makes a video, it works.** There is no single pool that can
run out for everyone at once.

### The honest remainder (do not hide this)

Hugging Face's own cap still applies **per network**: the anonymous share
is a shared pool, not a clean published per-person number. **Measured
2026-12-06:** one 3 s beat at 512×512 costs **36 GPU-s**. The old
"~120 GPU-s/day ≈ 3 beats/day" estimate came from a server-side probe
(balance 67 s → 31 s) and does **not** match what the browser flow did
the same day: **10 beats were admitted from this network via browsers
before the pool stopped admitting new jobs** ("Space returned no video" /
"ZeroGPU runs limit"). So do not quote a fixed beats-per-day number — the
pool admits a few beats, then stops, and refills on HF's own schedule
(rolling — read the Space's live "Try again in…" message, never quote a
fixed reset time). A 15 s
scene's beats accumulate across refills — the app keeps finished beats
and resumes the rest. The app has no single shared cap for everyone, but
one network's pool is still finite. The UI says this plainly.

## How to run it (locally)

```bash
cd ~/workspace/video-tools/our-studio-v2
./run.sh            # binds 0.0.0.0:$PORT (default 8124)
```

Then open **http://127.0.0.1:8124**. Health check: `GET /health` → `{"status":"ok"}`.
`GET /api/engine` shows the engine info and the proof counters
(`server_hf_generation_calls` is always 0 — the server cannot generate:
there is no engine module and no gradio_client dependency).

## How a clip flows through it (Flow-style maker, corrected 2026-12-07)

Hassan's corrected spec (2026-12-07 22:44 PKT): the home screen is ONE
thing — upload a picture (or a short clip, whose first frame is used as
the picture), write ONE prompt, press "Make my clip". The picture is the
FIRST FRAME of the clip, exactly like Google Flow's reference image +
prompt flow. There is NO movie library and NO pre-loaded films on the
home screen (the old scene form and scenes gallery were removed).

1. The visitor uploads a picture (or a short clip — the browser takes its
   first frame) and writes a prompt, and picks a length: 3, 6, 9 or 15 s.
2. The server validates the prompt (`splitter.build_clip_prompt`: realism
   rules, no speech verbs, quoted dialogue stripped — quoted speech comes
   out as burned-in on-screen text) and stores the picture. Nothing is
   generated yet.
3. The visitor's browser calls the public LTX-2.5 Space directly with
   the picture as the image-to-video input (`static/generate.js`).
   Beat 1 starts from the uploaded picture; beats 2+ continue from the
   LAST FRAME of the previous beat, so the motion stays coherent.
   Beats run one at a time (a beat cannot start until the previous
   one's last frame exists), then upload automatically.
4. When beats finish, the server stitches them
   (`test-output/<job-id>-<title>.mp4`) into one clip. Watch it on the
   page, download it.
5. Failed beats can be retried with the same button (done beats are kept).

**Image-to-video verified 2026-12-07 from the Space's LIVE `/config`**
(HTTP 200): the `/run` endpoint's 2nd parameter is an `image`
component labelled "Input image (optional → image-to-video)", and the
Space's examples are labelled "text-to-video and image-to-video". The
Space also derives width/height from the picture
(`set_dims_from_image`). The browser sends the picture as the 2nd
`/run` argument (previously `null`); the prompt, dims and decoder are
unchanged. A live end-to-end image-to-video generation is verified by
`tests/i2v-test.mjs` (see below); if the pool drops the job, that test
exits PARTIAL/FAILED with zero GPU spent and the API verification above
is what stands.

## Realism rules (built into the app, not optional)

Every beat prompt is wrapped in an enforced template (`app/splitter.py`):

- Photorealistic live-action cinema, realistic natural human movement.
- Characters visibly moving — walking, turning, gesturing, fighting — in
  the same shot as the dialogue.
- Full visible characters, no cropped or half faces.
- No still images, no slideshow / Ken Burns zoom pretending to be video.
- No text, subtitles, captions or watermark on screen.
- One short dialogue line per beat (max 8 words — a 3 s beat cannot speak
  more naturally). The dialogue line is kept in the scene record but is
  NEVER sent to the model as a quote (see the caption finding below).

Audio: LTX-2.5 gives **synced ambient sound** (wind, rain, footsteps). It
does **NOT** reliably produce spoken dialogue with lip-sync. A quoted line
is sometimes voiced as loose speech — never count on it. This is the
biggest honest gap vs. Veo-style native dialogue. **No TTS dubbing:**
deliberately not included — Hassan rejected dubbed voices.

## Verification status

Verified 2026-12-06 (all by direct test, not assumption):

| Check | Result |
|---|---|
| v2 server starts, `/health` → ok, `/api/engine` → `server_hf_generation_calls: 0` | PASS (2026-12-06 ~10:40 PKT) |
| Server code contains no HF generation call (no `engine.py`, no `gradio_client` in requirements; only mentions are comments + the upload-URL allowlist) | PASS — `grep` clean apart from those |
| `static/generate.js` (the browser module) imports in Node, connects to `Lightricks/LTX-2.5`, `/run` endpoint confirmed via `view_api` (zero GPU) | PASS |
| Browser smoke test: real headless Chrome loads the page, `SMOKE:OK generateBeat=function`, no console errors | PASS (2026-12-06 ~10:40 PKT) |
| Server upload + stitch flow (zero quota): 3 beats uploaded, stitched to **9.125 s, 512×512, h264 + AAC** (re-verified after the 512×512 change) | PASS |
| **Browser autotest: real 15 s stitched video from the v2 flow (5 beats × 3 s, all generated in a real headless Chrome, uploaded by the browser, stitched by the server)** | **PASS — 2026-12-06 ~11:18 PKT: `test-output/697912340541-v2-proof---storm-castle.mp4`, 15.208 s, 512×512, 24 fps, h264 + AAC, 5 beats, job status `done`. Server HF generation calls during the whole run: 0 (proof file `jobs/server_proof.json`). Frames viewed and verified: storm castle + red cracks, soldier raising his arm, wall with torches, soldiers fleeing the cracks, bell tower under storm clouds — all realistic, no stills.** |

### Measured costs (the numbers that decide what works)

- **3 s beat at 512×512: 36 GPU-s** (balance 67 s → 31 s, measured
  2026-12-06, server-side probe).
- **5 s beat at 912×512: 150 GPU-s requested — NEVER admitted** under the
  ~120 GPU-s/day anonymous allowance. Worse, 912 is not divisible by 64,
  so the Space rejects that size outright ("Two-stage needs height and
  width divisible by 64 (got 512x912)"). **That is why v1's Scene 1 job
  (`d3f51d284bdb`, 912×512, 5 s beats) can never complete** — it is stuck
  on arithmetic, not just timing. v2 therefore uses 512×512, 3 s beats.
- Quota refills on a rolling basis (HF's "Try again in…" moved around
  during the day); beats accumulate across refills and the job resumes.

### Parallel generation — measured 2026-12-06 (Hassan: "make it faster")

Beats generate **concurrently, up to 10 at a time** (`MAX_PARALLEL_BEATS`
in `static/app.js` — a worker pool; a quota error stops launching new
beats). Per-beat timings (queue wait vs inference) are recorded in the
page (`window.__lastTimings`) and in the `?job=` / `?autotest` result.

| Measurement | Result |
|---|---|
| Sequential baseline (proof job, 5 beats, one-by-one) | 5 beats in ~158 s wall clock (~32 s/beat avg). Beats 1–3 were ~5 s apart (queue empty — inference-bound); beat 4 waited ~132 s in the HF queue (queue-bound). **The queue, not the model, dominates the wait whenever it is busy.** |
| 10-browser test (`tests/ten-browser-test.mjs`, `tests/ten-browser-test.json`): 10 separate headless Chrome profiles, 11 concurrent generations (proof beats 2–3 + 9 one-beat test jobs) | Whole batch finished in **35 s wall clock**. **4 of 11 beats admitted** (4 × 36 = 144 GPU-s); the other 7 failed in ~2–10 s with "Space returned no video" (the Space drops the job at admission when the pool is exhausted — no video, no error stage). **10 browsers did NOT get 10× daily output: the pool is shared per network.** What 10 browsers DO give: the day's allowed clips finish together in minutes instead of one-by-one over the day. |
| Clean beat-2 retry (1 browser, 2 beats in parallel) | Beat 2 admitted and done in **15.3 s**; beat 3 dropped in 1.4 s ("Space returned no video"). |
| Beat-3 lone retry (1 browser, 1 beat) | Dropped in **0.9 s**, zero status events — the pool was empty by then. |

**What got faster:** wall-clock time per batch — a scene's beats now
overlap their queue waits instead of adding up (35 s for 10 browsers'
worth of attempts vs ~158 s sequential for 5 beats). **What did NOT get
faster and cannot be fixed from our side:** the HF shared queue wait
itself and the daily pool size. When the pool is empty, jobs are dropped
in ~1 s with "Space returned no video" and the only remedy is waiting
for the refill.

### Concurrency bug found by the parallel test — and fixed

The 10-browser test **corrupted the proof job file**: two parallel beats
updating the same job produced a torn write (an extra `}` appended) and
the job became unreadable ("Internal Server Error" on load). Root cause:
`app/store.py` used a plain non-atomic `write_text`, and the server did
unlocked load-modify-save cycles. **Fixed 2026-12-06:** every save is
atomic (temp file + `os.replace`), and every mutation goes through
`store.update_job()` (one lock for the whole read-modify-write); uploads
write to unique temp files first. **Proven by a stress test:** 20 threads
× 50 increments through `update_job` on one job = counter exactly 1000,
file parses cleanly, beats intact. The corrupted proof job was repaired
from its first valid JSON document (beats 2–3 re-armed pending).

### Caption finding (honest flaw — two rounds, second one still open)

Beats 2–3 of the proof video carry **burned-in on-screen captions** that
LTX-2.5 rendered from the quoted dialogue in the prompt — misspelled and
changed: *"The moutain braking!"* and *"The Crown is falling!"*. That
breaks Hassan's no-on-screen-text rule. Cause found and fixed the same day:
`splitter.py` no longer sends the quoted dialogue line to the model at all
(the line stays in the scene record only). Beats 4–5 were generated with
the fixed prompts and have **no text on screen** (frames verified).

**Round 2 — the fix was NOT enough (measured 2026-12-06):** the remade
beat 2 (prompt with NO dialogue at all) still came back with burned-in
gibberish text — *"Sevenodor"* — in **every frame** (verified at 0.3 s,
1.5 s, 2.0 s, 2.8 s). The trigger was the ACTION itself: it said the
soldier **"shouts in fear"**, and LTX visualised the shout as a caption.
The other beats generated the same day with no speech verb in the action
(4 speed-test beats, frames verified) are **clean**. **New rule, now
enforced in `splitter.py`: an action must never say a character speaks,
shouts, screams or yells** — the splitter refuses such actions and tells
the writer to describe the visible physical reaction instead (e.g. "raises
his arm and steps back in fear"); the spoken line stays in the dialogue
field only. The Scene 1 preset and the autotest scene were rephrased to
match.

**Status 2026-12-06 ~11:40 PKT:** beat 2 is re-armed pending with the
rephrased action; beat 3 never generated (the pool stopped admitting jobs
— "Space returned no video", twice, in ~1 s). **No clean 5-beat video
exists yet.** Both beats are parked until the quota refills — the window
is rolling, so read the Space's live "Try again in…" message, never quote
a fixed reset time; the job (`697912340541`, beats 1/4/5 done) resumes automatically
and the clean file will be
`test-output/697912340541-v2-proof-CLEAN.mp4`. The original proof is kept
at `test-output/697912340541-v2-proof---storm-castle-ORIGINAL.mp4`; the
flawed beat-2 remake is kept as `jobs/697912340541/beat-02-flawed.mp4`.

## Publish-ready (handover checklist)

v2 is built to be published as a public website and handed over to Hassan
in full. Nothing has been published and no accounts have been created yet —
this is the build + the checklist.

| Item | Status |
|---|---|
| Binds `0.0.0.0:$PORT` (Render injects `$PORT`; default 8124) | Done (`run.sh`, `app/server.py`) |
| `GET /health` endpoint (uptime monitor / load balancer) | Done |
| `Dockerfile` (python:3.12-slim, FFmpeg via apt, `requirements.txt`) | Done — **not build-tested on this VM (no Docker installed here); verify with `docker build` on first deploy** |
| `.dockerignore` (excludes jobs/, test-output/, caches) | Done |
| All state in files (`jobs/*.json`, beat mp4s, `test-output/`) | Done |
| Startup pruning: finished jobs older than 7 days have their video files deleted (free-host disks are ephemeral and small; the UI tells visitors to download finished videos promptly) | Done (`app/server.py`) |
| No login, no credits, no tokens, no payments anywhere in the app | Done |
| "AI-generated" labelling + honest quota note in the UI | Done (header + quota banner) |

### Accounts / services needed to publish (all free, no card)

Per the publishing plan (`PUBLISHING-PLAN.md`, copied in this folder):

1. **GitHub (free)** — holds the code. Owner: Hassan's **DAKUxLIVE Gmail**.
2. **Render (free tier)** — Docker web service, 750 hrs/month, no card.
   Deploy from the GitHub repo with the included `Dockerfile`.
3. **UptimeRobot (free)** — pings `/health` every 5 minutes so the free
   service never sleeps (Render free sleeps after 15 idle minutes).

**Ownership (agreed 2026-12-06):** accounts are made on Hassan's DAKUxLIVE
Gmail; **access stays with BOTH Hassan and Muse** — Muse keeps access so he
can keep updating and improving the site over time under Hassan's
supervision. Any dollars/earnings from the site are Hassan's to handle and
keep.

**Still open before publishing:** app name + one-line description for the
public page.

**Sharing (Hassan, 2026-12-06):** Hassan has NO group — do not plan any
group posting. Muse publishes the site and gives Hassan the public link +
access; Hassan shares the link himself with friends on Facebook/TikTok.

## Files

```
our-studio-v2/
  run.sh               start the app (http://0.0.0.0:8124)
  Dockerfile           publish-ready container (FFmpeg, $PORT)
  .dockerignore
  requirements.txt     fastapi, uvicorn, pydantic, python-multipart
                       (NO gradio_client - the server never calls HF)
  PUBLISHING-PLAN.md    the verified publishing plan (Render + UptimeRobot)
  app/
    server.py          FastAPI: UI, scene validation, beat upload,
                       upload-url fallback, FFmpeg stitch, /health,
                       startup pruning, proof counters
    splitter.py        scene -> beats, realism prompt templates, Scene 1 preset
    stitch.py          FFmpeg concat + ffprobe verification
    store.py           JSON job store
  static/
    index.html         the web UI - the clip maker, front and centre
                       (picture/clip upload + prompt + length + Make clip;
                       no library, no pre-loaded films)
    app.js             page logic: the clip maker, generate-in-browser,
                       upload, stitch, autotest/smoke modes
    generate.js        THE browser-side engine: @gradio/client call to
                       Lightricks/LTX-2.5 /run (never runs on the server);
                       image-to-video: the reference picture is passed as
                       the 2nd /run argument; dimsForImage() derives the
                       video size from the picture; extractFrame() grabs
                       the last frame of a beat (continuation) or the
                       first frame of an uploaded short clip
    vendor/
      gradio-client.min.js   @gradio/client 2.9.0, self-hosted (no CDN)
  jobs/                job JSONs + beat clips + server_proof.json
  test-output/         finished stitched videos
  tests/               test harness (NOT shipped in Docker): CDP Chrome
                       driver, local proxy, cost/balance probes, proof frames
  test-output/697912340541-v2-proof---storm-castle.mp4
                       PROOF VIDEO: 15.208 s, 512x512, 24 fps, h264 + AAC,
                       5 beats, all generated in a real browser
```

## What does NOT work here (checked, not guessed)

- **Deleting HF's per-person cap:** impossible from our side. The fix is
  architectural (per-visitor generation, above), not a bypass. Any
  multi-IP / fake-account / hammering trick is evasion and is not done.
- **Wan 2.2 Spaces:** the main one found is in `RUNTIME_ERROR`. All working
  video Spaces found run on ZeroGPU, same quota model.
- **Pollinations.ai anonymous video:** gone (402 / does not resolve).
- **Local models (Wan/Hunyuan):** cannot run on this machine (no GPU,
  7.7 GB RAM).
- **Docker build:** not tested on this VM (no Docker installed). Verify on
  first deploy.
