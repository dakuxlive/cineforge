"""Our Studio v2 - per-visitor browser-side generation.

ARCHITECTURE (this is the daily-limit fix):
- The SERVER never generates video and never calls Hugging Face. There is
  no engine module, no gradio_client dependency, no server-side quota state.
  The server only: serves the UI, validates scenes (splitter), receives
  finished beat clips uploaded from the visitor's browser, and stitches
  them with FFmpeg.
- GENERATION happens in the VISITOR'S BROWSER: static/generate.js uses the
  JavaScript Gradio client (@gradio/client) to call the public LTX-2.5
  Space (Lightricks/LTX-2.5, endpoint /run) directly from the visitor's
  own network. Hugging Face attributes that call to the VISITOR (their IP),
  so it spends the VISITOR's own anonymous share (~2 GPU-min/day), not one
  shared server share. The app as a whole therefore has no single daily cap:
  every visitor gets their own daily share.
- Why stitching stays server-side: FFmpeg concat + re-encode is already
  proven here (v1 stitch-test) and is exact; in-browser stitching would
  need ffmpeg.wasm (~30 MB download, slow, lossy re-encode) for no benefit.
  The server only ever downloads/uploads FINISHED video files - never a GPU
  call. A plain file download spends zero GPU quota.

Rules kept from v1: no login screen, no credits, no payments, no tokens,
no TTS/dubbing, realism prompt templates enforced by splitter.py,
no on-screen text, same scene splitter logic.

Run:  ./run.sh        (from ~/workspace/video-tools/our-studio-v2)
Then open http://127.0.0.1:8124 in a browser (on this machine).
Publish-ready: binds 0.0.0.0:$PORT (default 8124), has /health, ships a
Dockerfile with FFmpeg, and keeps all state in files under jobs/ and
test-output/ (see README for the handover checklist and the free-host
ephemeral-disk caveat).
"""

import json
import os
import threading
import time
import urllib.request
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import splitter, stitch, store

BASE = Path(__file__).resolve().parent.parent
JOBS_DIR = BASE / "jobs"
STATIC_DIR = BASE / "static"
OUT_DIR = BASE / "test-output"
PROOF_FILE = JOBS_DIR / "server_proof.json"

# The server makes ZERO calls to Hugging Face. This is structural, not a
# counter that something could forget to increment: no module in app/
# imports any HF client, and requirements.txt does not include one.
# The proof file records the (real) server-side facts for audit.
_proof_lock = threading.Lock()


def _proof() -> dict:
    try:
        return json.loads(PROOF_FILE.read_text())
    except Exception:
        return {"server_hf_generation_calls": 0, "beats_uploaded": 0,
                "beats_fetched_by_url": 0, "stitches": 0}


def _bump_proof(key: str) -> dict:
    with _proof_lock:
        p = _proof()
        p[key] = int(p.get(key, 0)) + 1
        PROOF_FILE.parent.mkdir(parents=True, exist_ok=True)
        store.atomic_write_text(PROOF_FILE, json.dumps(p, indent=2))
        return p


app = FastAPI(title="CineForge - AI Video Studio")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/sw.js")
def service_worker():
    """Service worker (PWA / TWA requirement). Must be served from the
    root scope, not under /static."""
    return FileResponse(STATIC_DIR / "sw.js",
                        media_type="application/javascript")


@app.get("/manifest.json")
def manifest():
    """Web App Manifest (PWA / Trusted Web Activity for the Play Store
    listing). Served from the root so the TWA can fetch it."""
    return FileResponse(STATIC_DIR / "manifest.json",
                        media_type="application/manifest+json")


@app.get("/privacy", response_class=HTMLResponse)
def privacy():
    """Privacy policy page (Play Store listing requires a privacy URL)."""
    return (STATIC_DIR / "privacy.html").read_text()


@app.get("/.well-known/assetlinks.json")
def assetlinks():
    """Digital Asset Links — proves the Play Store app (TWA) owns this
    domain. The file is generated from the release keystore's SHA-256
    fingerprint (see twa/assetlinks.json). 404 until the keystore exists."""
    f = STATIC_DIR / "assetlinks.json"
    if not f.exists():
        raise HTTPException(404, "assetlinks not configured yet")
    return FileResponse(f, media_type="application/json")


def _prune_old_finished_jobs() -> None:
    """Free-host disks are ephemeral and small: drop beat/output files of
    jobs that finished (done/partial/failed) more than 7 days ago. Finished
    videos should be downloaded promptly - the UI says so. Never touches
    jobs that are still in progress."""
    try:
        now = time.time()
        for job in store.list_jobs(JOBS_DIR):
            if job.get("status") not in ("done", "partial", "failed"):
                continue
            if now - float(job.get("updated_at") or 0) < 7 * 24 * 3600:
                continue
            job_dir = JOBS_DIR / job["id"]
            for f in job_dir.glob("beat-*.mp4"):
                f.unlink(missing_ok=True)
            out = (job.get("output") or {}).get("file")
            if out:
                Path(out).unlink(missing_ok=True)
    except Exception:
        pass  # pruning must never break startup


_prune_old_finished_jobs()


# ---------------------------------------------------------------- API models
class BeatIn(BaseModel):
    action: str
    dialogue: str = ""


class SceneIn(BaseModel):
    title: str
    setting: str = ""
    beats: list


class BeatStatusIn(BaseModel):
    status: str
    error: str = ""


class BeatUrlIn(BaseModel):
    url: str


# ---------------------------------------------------------------- helpers
def _beat_file(job_id: str, index: int) -> Path:
    return JOBS_DIR / job_id / f"beat-{index:02d}.mp4"


def _slug(text: str) -> str:
    s = "".join(c if c.isalnum() else "-" for c in text.lower()).strip("-")
    return s[:40] or "scene"


def _get_job_or_404(job_id: str) -> dict:
    job = store.load_job(JOBS_DIR, job_id)
    if not job:
        raise HTTPException(404, "scene not found")
    return job


def _get_beat_or_404(job: dict, index: int) -> dict:
    for b in job["beats"]:
        if b["index"] == index:
            return b
    raise HTTPException(404, "beat not found")


def _finalize_beat_upload(job_id: str, index: int, tmp_path: Path,
                          info: dict) -> dict:
    """Move a probed beat file into place and mark the beat done, inside
    one locked read-modify-write (store.update_job). Raises 409 if the
    beat finished meanwhile (the temp file is left for the caller to
    delete). The probe happens BEFORE this call, outside the lock."""
    final_path = _beat_file(job_id, index)

    def _mutate(job: dict) -> dict:
        beat = _get_beat_or_404(job, index)
        if beat.get("status") == "done":
            raise HTTPException(409, "beat is already done")
        os.replace(tmp_path, final_path)
        beat.update({"status": "done", "file": str(final_path),
                     "seconds": round(info["duration"], 2), "error": None})
        return beat

    beat = store.update_job(JOBS_DIR, job_id, _mutate)
    if beat is None:
        raise HTTPException(404, "scene not found")
    return beat


# ---------------------------------------------------------------- routes
@app.get("/health")
def health():
    """Uptime-monitor / load-balancer health check. No HF, no quota."""
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC_DIR / "index.html").read_text()


@app.get("/api/engine")
def api_engine():
    """Honest engine info. The server holds no quota because it generates
    nothing - generation happens in each visitor's own browser."""
    return {
        "engine": "Hugging Face ZeroGPU (LTX-2.5) - called from YOUR browser",
        "space": "Lightricks/LTX-2.5",
        "server_hf_generation_calls": _proof()["server_hf_generation_calls"],
        "your_daily_share": ("Hugging Face's anonymous share is a shared "
                             "pool per network, not a fixed per-person "
                             "number. Measured 2026-12-06: one 3s beat "
                             "costs 36 GPU-s; 10 beats were admitted from "
                             "this network in one day before the pool "
                             "stopped admitting new jobs ('Space returned "
                             "no video' / 'ZeroGPU runs limit'). Beats now "
                             "generate up to 10 at a time, so a batch "
                             "finishes in minutes when the pool has room; "
                             "a 15s scene's beats accumulate across "
                             "refills - the app keeps finished beats and "
                             "resumes."),
        "note": ("The server never calls Hugging Face and spends no quota: "
                 "it only receives your finished beats and stitches them. "
                 "Each visitor's browser spends that visitor's own share."),
        "proof": _proof(),
    }


@app.get("/api/scenes")
def api_list():
    return store.list_jobs(JOBS_DIR)


@app.post("/api/scenes")
def api_create(scene: SceneIn):
    """Validate the scene and create the job. Nothing is generated here -
    the visitor's browser generates the beats (see /api/engine)."""
    try:
        beats = splitter.split_scene(scene.model_dump())
    except splitter.BeatError as e:
        raise HTTPException(400, str(e))
    job = store.create_job(JOBS_DIR, scene.title.strip(),
                           scene.setting.strip(), beats)
    return job


@app.get("/api/scenes/{job_id}")
def api_get(job_id: str):
    return _get_job_or_404(job_id)


# ---------------------------------------------------------------- clips
# Flow-style maker (corrected spec, Hassan 2026-12-07 22:44 PKT): the
# visitor uploads ONE picture (or a short clip - the browser takes its
# first frame) and writes ONE prompt; the browser generates the clip
# from that picture + prompt. No movie library, no pre-loaded films.
# The clip is a normal job (kind="clip") so the existing beat
# upload/stitch/download routes work unchanged; only the home screen
# changed. The server still never calls Hugging Face - it only stores
# the reference picture and stitches finished beats.
CLIP_IMAGE_MAX_MB = 20
CLIP_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}


@app.post("/api/clips")
async def api_create_clip(prompt: str = Form(""), length: int = Form(3),
                          image: UploadFile = File(...)):
    """Create a clip job from one picture + one prompt.

    The picture arrives here only for the record (and so the browser can
    fetch it again on retry); generation still happens in the visitor's
    browser, which already holds the file. length is the clip length in
    seconds: 3, 6, 9 or 15 (1-5 beats of 3s).
    """
    if (image.content_type or "") not in CLIP_IMAGE_TYPES:
        raise HTTPException(400, "reference must be a picture (JPEG, PNG, WebP)")
    try:
        beats = splitter.clip_beats(prompt, length)
    except splitter.BeatError as e:
        raise HTTPException(400, str(e))
    title = (prompt.strip().split(".")[0] or "Clip")[:40] or "Clip"
    job = store.create_job(JOBS_DIR, title, "", beats)
    ext = {"image/jpeg": ".jpg", "image/png": ".png",
           "image/webp": ".webp", "image/gif": ".gif"}[image.content_type]
    ref_path = JOBS_DIR / job["id"] / f"ref-image{ext}"
    ref_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        size = 0
        with ref_path.open("wb") as f:
            while True:
                chunk = await image.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > CLIP_IMAGE_MAX_MB * 1024 * 1024:
                    raise HTTPException(400, "picture too large (>20 MB)")
                f.write(chunk)
    except HTTPException:
        ref_path.unlink(missing_ok=True)
        raise

    def _mark(j: dict) -> dict:
        j["kind"] = "clip"
        j["prompt"] = prompt.strip()
        j["length_s"] = length
        j["ref_image"] = str(ref_path)
        return j

    job = store.update_job(JOBS_DIR, job["id"], _mark)
    return job


@app.get("/api/clips/{job_id}/ref-image")
def api_clip_ref_image(job_id: str):
    """Serve the stored reference picture (browser re-fetch on retry)."""
    job = _get_job_or_404(job_id)
    ref = job.get("ref_image")
    if not ref or not Path(ref).exists():
        raise HTTPException(404, "no reference picture stored")
    return FileResponse(ref)


@app.post("/api/scenes/{job_id}/beats/{index}/status")
def api_beat_status(job_id: str, index: int, body: BeatStatusIn):
    """Browser heartbeat: lets the gallery show live per-beat progress
    (generating / uploading / failed) even before a file arrives."""
    if body.status not in ("pending", "generating", "uploading", "done", "failed"):
        raise HTTPException(400, "bad status")

    def _mutate(job: dict) -> dict:
        beat = _get_beat_or_404(job, index)
        if beat.get("status") == "done" and body.status != "done":
            raise HTTPException(409, "beat is already done")
        beat["status"] = body.status
        beat["error"] = body.error[:300] if body.error else None
        if body.status == "generating" and job.get("status") in ("created",):
            job["status"] = "generating"
        return beat

    beat = store.update_job(JOBS_DIR, job_id, _mutate)
    if beat is None:
        raise HTTPException(404, "scene not found")
    return beat


@app.post("/api/scenes/{job_id}/beats/{index}/upload")
async def api_beat_upload(job_id: str, index: int, file: UploadFile = File(...)):
    """Receive a finished beat clip generated in the visitor's browser.
    This is a plain file upload - it spends zero GPU quota. The bytes go
    to a unique temp file first (two parallel beats of one job must never
    write the same path at once), then _finalize_beat_upload moves it
    into place inside one locked update."""
    job = _get_job_or_404(job_id)
    beat = _get_beat_or_404(job, index)
    if beat.get("status") == "done":
        raise HTTPException(409, "beat is already done")
    tmp = _beat_file(job_id, index).with_name(
        f"beat-{index:02d}.tmp-{uuid.uuid4().hex[:8]}.mp4")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        size = 0
        with tmp.open("wb") as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > 100 * 1024 * 1024:
                    raise HTTPException(400, "beat file too large (>100 MB)")
                f.write(chunk)
    except HTTPException:
        tmp.unlink(missing_ok=True)
        raise
    try:
        info = stitch.probe(str(tmp))
    except Exception:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, "uploaded file is not a playable video")
    try:
        beat = _finalize_beat_upload(job_id, index, tmp, info)
    except HTTPException:
        tmp.unlink(missing_ok=True)
        raise
    _bump_proof("beats_uploaded")
    return beat


@app.post("/api/scenes/{job_id}/beats/{index}/upload-url")
def api_beat_upload_url(job_id: str, index: int, body: BeatUrlIn):
    """Fallback when the browser cannot fetch the finished beat file itself
    (e.g. CORS): the server downloads the FINISHED file from the Space.
    A plain file download is not a generation call and spends zero GPU
    quota - the video was already generated in the visitor's browser."""
    from urllib.parse import urlparse

    job = _get_job_or_404(job_id)
    beat = _get_beat_or_404(job, index)
    if beat.get("status") == "done":
        raise HTTPException(409, "beat is already done")
    host = (urlparse(body.url).hostname or "").lower()
    if not (host.endswith(".hf.space")
            or host in ("cdn-lfs.huggingface.co", "huggingface.co")):
        raise HTTPException(400, "URL must be a Hugging Face file URL")
    tmp = _beat_file(job_id, index).with_name(
        f"beat-{index:02d}.tmp-{uuid.uuid4().hex[:8]}.mp4")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        req = urllib.request.Request(body.url, headers={"User-Agent": "OurStudio-v2"})
        size = 0
        with urllib.request.urlopen(req, timeout=300) as r, tmp.open("wb") as f:
            while True:
                chunk = r.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > 100 * 1024 * 1024:
                    raise HTTPException(400, "beat file too large (>100 MB)")
                f.write(chunk)
    except HTTPException:
        tmp.unlink(missing_ok=True)
        raise
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, f"could not download beat file: {e}"[:300])
    try:
        info = stitch.probe(str(tmp))
    except Exception:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, "downloaded file is not a playable video")
    try:
        beat = _finalize_beat_upload(job_id, index, tmp, info)
    except HTTPException:
        tmp.unlink(missing_ok=True)
        raise
    _bump_proof("beats_fetched_by_url")
    return beat


@app.post("/api/scenes/{job_id}/stitch")
def api_stitch(job_id: str):
    """Stitch the finished beats with FFmpeg into one scene video."""
    job = _get_job_or_404(job_id)
    made = [b["file"] for b in sorted(job["beats"], key=lambda x: x["index"])
            if b.get("status") == "done" and b.get("file")]
    if not made:
        raise HTTPException(400, "no finished beats to stitch yet")
    store.update_job(JOBS_DIR, job_id,
                     lambda j: j.update({"status": "stitching"}))
    out_path = OUT_DIR / f"{job_id}-{_slug(job['title'])}.mp4"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        info = stitch.stitch_clips(made, str(out_path))
    except Exception as e:
        def _set_failed(j: dict) -> None:
            j["status"] = "failed"
            j["error"] = f"Stitching failed: {e}"
        store.update_job(JOBS_DIR, job_id, _set_failed)
        raise HTTPException(500, f"stitching failed: {e}"[:300])
    info = {"file": str(out_path), **info}

    def _set_output(j: dict) -> dict:
        j["output"] = info
        done = sum(1 for b in j["beats"] if b["status"] == "done")
        j["status"] = "done" if done == len(j["beats"]) else "partial"
        if j["status"] == "partial":
            j["error"] = (f"Stitched from {done}/{len(j['beats'])} beats - "
                          "some beats failed. Retry them to complete the scene.")
        else:
            j["error"] = None
        return j

    job = store.update_job(JOBS_DIR, job_id, _set_output)
    _bump_proof("stitches")
    return job


@app.post("/api/scenes/{job_id}/retry")
def api_retry(job_id: str):
    """Reset failed beats to pending so the browser can generate them again.
    Done beats are kept."""
    def _mutate(job: dict) -> dict:
        for b in job["beats"]:
            if b["status"] == "failed":
                b["status"] = "pending"
                b["error"] = None
        job["status"] = "created"
        job["error"] = None
        return job

    job = store.update_job(JOBS_DIR, job_id, _mutate)
    if job is None:
        raise HTTPException(404, "scene not found")
    return job


@app.get("/api/preset/scene1")
def api_preset():
    return splitter.SCENE1_PRESET


@app.get("/api/download/{job_id}")
def api_download(job_id: str):
    job = _get_job_or_404(job_id)
    if not job.get("output"):
        raise HTTPException(404, "no finished video yet")
    return FileResponse(job["output"]["file"], media_type="video/mp4",
                        filename=f"{_slug(job['title'])}.mp4")


@app.get("/api/beat/{job_id}/{index}")
def api_beat(job_id: str, index: int):
    f = _beat_file(job_id, index)
    if not f.exists():
        raise HTTPException(404, "beat not ready yet")
    return FileResponse(str(f), media_type="video/mp4")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.server:app",
                host=os.environ.get("HOST", "0.0.0.0"),
                port=int(os.environ.get("PORT", "8124")))
