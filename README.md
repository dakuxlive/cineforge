# ReelForge v3 — video engine

Public name: **ReelForge**. Engine display name: **Forge Standard**.
Code dir `cineforge-v3`, GitHub repo `dakuxlive/cineforge`, Railway URL unchanged.

## Files (this agent)

- `app/engine.py` — generation + stitching + verification + CLI smoke test
- `app/prompt.py` — prompt sanitizer + realism suffix
- `app/__init__.py`
- `requirements.txt` — `gradio_client==2.7.2` (pinned, tested 2026-12-09)

## Interface (backend codes against this — do not change signatures)

- `PoolBusyError(RuntimeError)` — free GPU pool refused; charge nothing.
- `EngineError(RuntimeError)` — any other engine failure.
- `sanitize_prompt(prompt) -> (clean_prompt, error_or_None)`
- `generate_beat(prompt, image_path, dst_path, duration=3.0) -> str`
- `extract_last_frame(video_path, out_path) -> str`
- `generate_clip(prompt, image_path, seconds, aspect, workdir) -> str`
- `stitch_clips(clip_paths, dst_path) -> str`
- `verify_clip(path) -> dict` — `{duration, width, height, has_video,
  has_audio, black_ratio, black_duration}`; raise before charging on failure.
- `thumbnail(path, out_path) -> str`

## Notes for the backend / deploy agent

- Run with the venv python that has gradio_client:
  `~/workspace/video-tools/venv/bin/python` (system python3 does NOT have it).
  On Railway, install from `requirements.txt`.
- `HF_TOKEN` is read from the environment at call time; absent = anonymous.
  Never log it. `NO_PROXY`/`no_proxy` are set by the engine before creating
  the gradio Client.
- Smoke test:
  `~/workspace/video-tools/venv/bin/python -m app.engine --prompt "..." --out /tmp/reelforge-test.mp4 --seconds 4`
  Prints `VIDEO <path> <duration>s`, `POOL_BUSY <reason>`, or `ERROR <reason>`.
- No Google branding or model names anywhere in this code. No TTS/dubbing.
  No placeholder/black/slideshow output ever.

---

# ReelForge v3 — backend + credits system

Public name: **ReelForge**. Engine display name: **Forge Standard**.
Code dir `cineforge-v3`, GitHub repo `dakuxlive/cineforge`, Railway URL
https://cineforge-production-24e57e1a.up.railway.app/ (unchanged).

## Files (backend agent)

- `app/server.py` — FastAPI app, static serving, all API routes
- `app/db.py` — SQLite setup + schema (DB file `data/reelforge.db`)
- `app/auth.py` — register/login/logout/me, HMAC session cookie,
  PBKDF2-HMAC-SHA256 password hashing (stdlib only)
- `app/credits.py` — ledger + daily allowance + charging logic
- `app/jobs.py` — background job runner (thread pool, max 2 concurrent)
- `Dockerfile`, `.gitignore`, `.dockerignore`

## Setup / run locally

```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
ADMIN_PASSWORD='<admin password>' SECRET_KEY='<long random string>' \
  ./venv/bin/python -m uvicorn app.server:app --port 8124
```

Or with Docker:

```bash
docker build -t reelforge .
docker run -p 8124:8124 -e ADMIN_PASSWORD=... -e SECRET_KEY=... reelforge
```

## Env vars

| Var | Required | Notes |
|---|---|---|
| `ADMIN_PASSWORD` | yes (prod) | Password for the seeded admin users `hassan` + `muse`. If unset, a random password is generated and printed ONCE in the startup log. |
| `SECRET_KEY` | yes (prod) | HMAC key for session cookies. Default dev key is used locally with a loud warning — never use it in production. |
| `HF_TOKEN` | no | Read by the engine at call time. Absent = anonymous (shared guest pool). Never logged or stored. |
| `PORT` | no | Default 8124. |

## Credits

- Regular users: **50 free credits/day**, granted lazily, topped up TO 50
  (never above 50 from daily grants). Unused daily credits do NOT roll over.
  Refresh: next midnight Asia/Karachi.
- Admins (`hassan`, `muse`): **unlimited**. Generations are still written to
  the ledger with delta=0, reason `generation`.
- Costs: 8s clip = 10 credits, 4s clip = 5 credits; each extra output
  multiplies (x2 = 2x). Same cost across text / frames / ingredients.
- **Failed generations are NEVER charged.** Credits are charged only after
  a real video file exists on disk and `verify_clip` passes. Pool-busy
  jobs cost nothing and write no ledger row.
- Every balance change goes through `credits.apply_delta()` in ONE SQLite
  transaction (ledger row + balance update together).
- Buying credits: `POST /api/credits/buy` records a request (no payment
  processing — admin approves it in the admin panel, which grants the
  credits with reason `purchase`).

## API contract (as built)

Auth: session cookie `reelforge_session`. All `/api/*` except
`/api/auth/*` and `/health` require login. Errors are
`{error: <Roman Urdu string>, code: <machine code>}`.

- `GET /health` → `{"status": "ok"}` (no auth)
- `POST /api/auth/register {username, password}` → creates role `user`
- `POST /api/auth/login {username, password}` → sets cookie
- `POST /api/auth/logout`
- `GET /api/auth/me` → `{username, role, credits, daily_allowance, unlimited}`
- `GET /api/credits` → `{balance, daily_allowance: 50, unlimited, refresh_at, history: last 50 ledger rows}` (admins: `balance: null, unlimited: true`)
- `GET /api/credits/cost?mode=text|frames|ingredients&seconds=4|8&outputs=1..4` → `{cost, seconds, outputs}`
- `POST /api/credits/buy {amount, contact}` → purchase request (pending)
- `GET /api/credits/purchases` → own requests
- Admin only (else 403): `GET /api/admin/users`, `POST /api/admin/credits/grant {username, amount}`, `GET /api/admin/purchases`, `POST /api/admin/purchases/{id}/approve|reject`
- `GET /api/projects` · `POST /api/projects {title?}` · `GET /api/projects/{id}` (project + clips + ingredients + uploads + scenes) · `PATCH /api/projects/{id} {title}` · `DELETE /api/projects/{id}` (also deletes asset files)
- `POST /api/projects/{id}/ingredients` (multipart: name, kind, description, optional image) · `GET /api/projects/{id}/ingredients` · `DELETE /api/ingredients/{id}`
- `POST /api/projects/{id}/uploads` (multipart image, JPEG/PNG/WebP, max 10 MB) → `{asset_id, url, width, height}`
- `POST /api/projects/{id}/generate {prompt, mode, aspect, seconds, outputs, start_image_id?, end_image_id?, ingredient_ids?}` → 202 `{job_id, cost, status: "queued"}`. Insufficient credits → 402. Engine missing → 503 `engine_not_ready`. Bad prompt → 400 (Roman Urdu + English from the sanitizer).
- `GET /api/projects/{id}/jobs/{job_id}` → job + clips
- `GET /api/clips/{id}` → clip + url/thumb_url/favorite/history
- `PATCH /api/clips/{id} {title}` → rename a clip (owning user only), returns the updated clip
- `GET /api/clips/{id}/gif` → animated GIF download (480px, 10 fps, generated on demand with ffmpeg, cached under `data/gifs/`)
- `POST /api/clips/{id}/reuse` → `{prompt}`
- `POST /api/clips/{id}/favorite {favorite: bool}`
- `DELETE /api/clips/{id}` → move to bin (`deleted=1`, file kept 7 days)
- `POST /api/scenes {project_id, clip_ids (max 10), title?}` → 202 `{scene_id, status: "queued"}`
- `GET /api/scenes/{id}` → `{status, url, duration}` · `GET /api/projects/{id}/scenes`
- `GET /media/{uploads|clips|thumbs|scenes}/{file}` → owning logged-in user only (else 403)
- Static files served from `static/` at `/` and `/static/*`; SPA fallback to `index.html` for non-`/api` routes (a minimal placeholder page is served if `static/index.html` is absent).

## Honest limits

- The video engine is a free Hugging Face Space (shared ZeroGPU pool).
  The pool is often empty — a generation then returns `pool_busy`, which
  is a CORRECT result, not a bug, and costs nothing. Quota numbers are
  measured, never promised (see `our-studio/LESSONS-LEARNED.md`).
- One 8s clip costs 2–3 Space beats; a generation can take minutes when
  the pool admits it. Max 2 concurrent generations.
- Deleted clips' files are kept 7 days; no automatic purge job exists
  yet in v3 (rows stay in the DB, files stay on disk until a purge runs).
- No payment processing: "buy credits" is a request the admin approves
  by hand. No Google branding or model names anywhere; engine display
  name is "Forge Standard".
