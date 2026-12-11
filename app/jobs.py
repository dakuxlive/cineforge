"""ReelForge — background job runner.

- Thread pool, max 2 concurrent generations.
- Charging rule (Flow does this): FAILED generations are NEVER charged.
  Credits are charged ONLY after a real video file exists on disk and
  verify_clip passes. PoolBusy -> job 'pool_busy', NO charge, NO ledger
  row. Any other error -> job 'failed', NO charge.
- The engine (app/engine.py) and prompt sanitizer (app/prompt.py) are
  owned by the engine agent and imported LAZILY, so the server starts
  and serves /health even when they are absent. Missing engine ->
  job 'failed', error 'engine not ready'.
- File writes are atomic (temp file + os.replace) inside the engine;
  clip rows and ledger writes here go through SQLite transactions.
"""

import json
import os
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import credits, db

_executor = ThreadPoolExecutor(max_workers=2)
_lock = threading.RLock()


def _now():
    return credits.now_iso()


# ---------------------------------------------------------------- engine
def _load_engine():
    """Returns (engine_module, error_str). None error means ready."""
    try:
        from app import engine  # noqa: F401  (owned by the engine agent)
        return engine, None
    except Exception as e:  # module missing, or its own import failed
        return None, f"engine not ready: {e}"


def _load_sanitizer():
    """Returns (sanitize_prompt, error_str)."""
    try:
        from app.prompt import sanitize_prompt  # owned by the engine agent
        return sanitize_prompt, None
    except Exception as e:
        return None, f"engine not ready: {e}"


def _is_pool_busy(exc: Exception) -> bool:
    name = type(exc).__name__
    if name in ("PoolBusyError", "QuotaError"):
        return True
    msg = str(exc).lower()
    return ("pool busy" in msg or "zerogpu" in msg
            or "quota" in msg or "exceeded your" in msg
            or "space returned no video" in msg)


def _verify_clip(engine, path: str) -> bool:
    verify = getattr(engine, "verify_clip", None)
    if callable(verify):
        try:
            return bool(verify(path))
        except Exception:
            return False
    # Fallback: file exists, non-empty, ffprobe sees a video stream.
    p = Path(path)
    if not p.exists() or p.stat().st_size == 0:
        return False
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=codec_type",
             "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=60)
        return out.returncode == 0 and "video" in out.stdout
    except Exception:
        return False


def _generate_one(engine, model_prompt: str, image_path, seconds: int,
                  aspect: str, workdir: str, dst_path: str) -> str:
    """Call the engine to build one clip and move the result atomically
    to dst_path. Real interface (engine agent, app/engine.py):
        generate_clip(prompt, image_path, seconds, aspect, workdir)
            -> workdir/clip.mp4
    generate_beat(prompt, image_path, dst_path, duration) is kept as a
    fallback for an older engine. Returns dst_path."""
    fn = getattr(engine, "generate_clip", None)
    if callable(fn):
        result = fn(model_prompt, image_path, seconds, aspect, workdir)
        src = Path(result)
        if not src.exists() or src.stat().st_size == 0:
            raise RuntimeError("Engine ne khaali video di")
        tmp = str(dst_path) + ".tmp"
        try:
            import shutil
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst_path)
        finally:
            if Path(tmp).exists():
                os.unlink(tmp)
        return dst_path
    beat = getattr(engine, "generate_beat", None)
    if not callable(beat):
        raise RuntimeError("engine not ready: no generate_clip/generate_beat")
    return beat(model_prompt, image_path, dst_path,
                duration=float(seconds))


def _make_thumb(video_path: str, thumb_path: str) -> None:
    """One frame at 1s, 320px wide. Best effort — a missing thumb never
    fails a clip. Temp file keeps a .jpg suffix: ffmpeg guesses the
    output format from the extension."""
    tmp = str(thumb_path) + ".tmp.jpg"
    try:
        out = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", "1", "-i", video_path,
             "-frames:v", "1", "-vf", "scale=320:-1", tmp],
            capture_output=True, text=True, timeout=120)
        if out.returncode == 0 and Path(tmp).exists():
            os.replace(tmp, thumb_path)
        elif Path(tmp).exists():
            os.unlink(tmp)
    except Exception:
        pass


def _update_job(job_id: str, **fields):
    fields["updated_at"] = _now()
    sets = ", ".join(f"{k} = ?" for k in fields)
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                conn.execute(f"UPDATE jobs SET {sets} WHERE id = ?",
                             (*fields.values(), job_id))
    finally:
        conn.close()


def _get_job(job_id: str):
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?",
                           (job_id,)).fetchone()
        return db.row_to_dict(row)
    finally:
        conn.close()


def _touch_project(project_id: str):
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                conn.execute(
                    "UPDATE projects SET updated_at = ? WHERE id = ?",
                    (_now(), project_id))
    finally:
        conn.close()


def _build_model_prompt(job: dict) -> str:
    """Base prompt + descriptions of @-mentioned ingredients. Dialogue
    is NOT added here — the sanitizer (engine agent) strips quoted
    dialogue / speech verbs before the prompt ever reaches the model."""
    prompt = job["prompt"]
    ids = json.loads(job.get("ingredient_ids") or "[]")
    if not ids:
        return prompt
    conn = db.connect()
    try:
        descs = []
        for ing_id in ids:
            row = conn.execute(
                "SELECT name, description FROM ingredients WHERE id = ?",
                (ing_id,)).fetchone()
            if row and row["description"]:
                descs.append(f"{row['name']}: {row['description']}")
    finally:
        conn.close()
    if descs:
        prompt = prompt + "\n\nCharacters and objects in this shot:\n" + \
            "\n".join(f"- {d}" for d in descs)
    return prompt


# ---------------------------------------------------------------- jobs
def submit_job(job_id: str):
    _executor.submit(_run_job, job_id)


def _run_job(job_id: str):
    job = _get_job(job_id)
    if not job:
        return
    _update_job(job_id, status="generating")
    engine, err = _load_engine()
    if engine is None:
        _update_job(job_id, status="failed",
                    error="Engine abhi tayyar nahi hai — thodi der baad "
                          "try karein")
        print(f"[jobs] {job_id}: engine missing ({err})", flush=True)
        return

    model_prompt = _build_model_prompt(job)
    aspect = job["aspect"]
    seconds = job["seconds"]
    outputs = job["outputs"]
    cost_per_output = job["cost"] // max(1, outputs)

    # Start image conditioning: whenever the job carries a start image,
    # use it for beat 1 — whatever mode says. Gating this on
    # mode == "frames" silently dropped the user's picture on the
    # normal Media-upload path (default mode is ingredients), so the
    # clip ignored their image (Hassan's Dec 11 clip).
    start_image = None
    if job.get("start_image_id"):
        conn = db.connect()
        try:
            row = conn.execute(
                "SELECT file_path FROM assets WHERE id = ?",
                (job["start_image_id"],)).fetchone()
            if row:
                start_image = row["file_path"]
        finally:
            conn.close()
    print(f"[jobs] {job_id}: mode={job['mode']} "
          f"start_image_id={job.get('start_image_id')} "
          f"conditioning_image={start_image}", flush=True)

    clip_ids = []
    user = None
    conn = db.connect()
    try:
        row = conn.execute("SELECT role FROM users WHERE id = ?",
                           (job["user_id"],)).fetchone()
        user = db.row_to_dict(row)
    finally:
        conn.close()
    role = (user or {}).get("role", "user")

    for i in range(outputs):
        clip_id = uuid.uuid4().hex
        dst = db.CLIPS_DIR / f"{clip_id}.mp4"
        workdir = db.CLIPS_DIR / f"{clip_id}.work"
        try:
            _generate_one(engine, model_prompt, start_image, seconds,
                          aspect, str(workdir), str(dst))
        except Exception as e:
            import shutil
            shutil.rmtree(workdir, ignore_errors=True)
            if _is_pool_busy(e):
                _update_job(job_id, status="pool_busy",
                            error="GPU pool busy hai, thodi der baad try "
                                  "karein",
                            clip_ids=json.dumps(clip_ids))
                print(f"[jobs] {job_id}: pool busy, no charge", flush=True)
                return
            _update_job(job_id, status="failed",
                        error=f"Generation fail ho gayi: {str(e)[:200]}",
                        clip_ids=json.dumps(clip_ids))
            print(f"[jobs] {job_id}: failed ({e})", flush=True)
            return
        if not _verify_clip(engine, str(dst)):
            import shutil
            shutil.rmtree(workdir, ignore_errors=True)
            _update_job(job_id, status="failed",
                        error="Video verify nahi hui — dobara try karein",
                        clip_ids=json.dumps(clip_ids))
            print(f"[jobs] {job_id}: verify failed, no charge", flush=True)
            return

        import shutil
        shutil.rmtree(workdir, ignore_errors=True)

        # SUCCESS ONLY NOW: save clip row + charge credits.
        title = (job["prompt"][:40] or "Clip").strip()
        thumb = db.THUMBS_DIR / f"{clip_id}.jpg"
        _make_thumb(str(dst), str(thumb))
        conn = db.connect()
        try:
            with db._lock:
                with conn:
                    conn.execute(
                        "INSERT INTO clips (id, project_id, user_id,"
                        " job_id, title, prompt, mode, aspect, seconds,"
                        " cost, file_path, thumb_path, created_at)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (clip_id, job["project_id"], job["user_id"],
                         job_id, title, job["prompt"], job["mode"],
                         aspect, seconds, cost_per_output, str(dst),
                         str(thumb) if thumb.exists() else None, _now()))
                    # Version history: count of earlier same-prompt clips
                    # in this project + 1.
                    n = conn.execute(
                        "SELECT COUNT(*) FROM clips WHERE project_id = ?"
                        " AND prompt = ?",
                        (job["project_id"], job["prompt"])).fetchone()[0]
                    conn.execute(
                        "INSERT INTO clip_versions (clip_id, version,"
                        " prompt, created_at) VALUES (?, ?, ?, ?)",
                        (clip_id, n, job["prompt"], _now()))
        finally:
            conn.close()
        clip_ids.append(clip_id)
        try:
            credits.record_generation(job["user_id"], role,
                                      cost_per_output, job_id)
        except Exception as e:
            print(f"[jobs] {job_id}: CHARGE FAILED for clip {clip_id}: {e}",
                  flush=True)
        _touch_project(job["project_id"])

    _update_job(job_id, status="done", error=None,
                clip_ids=json.dumps(clip_ids))
    print(f"[jobs] {job_id}: done, {len(clip_ids)} clip(s)", flush=True)


# ---------------------------------------------------------------- scenes
def submit_scene(scene_id: str):
    _executor.submit(_run_scene, scene_id)


def _update_scene(scene_id: str, **fields):
    fields["updated_at"] = _now()
    sets = ", ".join(f"{k} = ?" for k in fields)
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                conn.execute(f"UPDATE scenes SET {sets} WHERE id = ?",
                             (*fields.values(), scene_id))
    finally:
        conn.close()


def _ffmpeg_concat(paths, dst_path: str) -> str:
    """~15-line concat fallback. Prefers engine.stitch_clips when the
    engine agent provides it."""
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".txt",
                                    delete=False) as f:
        for p in paths:
            f.write(f"file '{p}'\n")
        list_path = f.name
    # Temp file keeps a .mp4 suffix: ffmpeg guesses the output format
    # from the extension, and ".tmp" has no format.
    tmp = str(dst_path) + ".tmp.mp4"
    try:
        out = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", list_path, "-c", "copy", tmp],
            capture_output=True, text=True, timeout=600)
        if out.returncode != 0 or not Path(tmp).exists():
            raise RuntimeError(f"ffmpeg concat fail: {out.stderr[-200:]}")
        os.replace(tmp, dst_path)
        return dst_path
    finally:
        os.unlink(list_path)
        if Path(tmp).exists():
            os.unlink(tmp)


def _run_scene(scene_id: str):
    conn = db.connect()
    try:
        scene = db.row_to_dict(conn.execute(
            "SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone())
    finally:
        conn.close()
    if not scene:
        return
    _update_scene(scene_id, status="generating")
    clip_ids = json.loads(scene["clip_ids"] or "[]")
    conn = db.connect()
    try:
        paths = []
        for cid in clip_ids:
            row = conn.execute(
                "SELECT file_path FROM clips WHERE id = ? AND deleted = 0",
                (cid,)).fetchone()
            if row:
                paths.append(row["file_path"])
    finally:
        conn.close()
    if not paths:
        _update_scene(scene_id, status="failed",
                      error="Scene ke liye koi clip nahi mili")
        return
    dst = db.SCENES_DIR / f"{scene_id}.mp4"
    try:
        engine, _ = _load_engine()
        stitch = getattr(engine, "stitch_clips", None) if engine else None
        if callable(stitch):
            stitch(paths, str(dst))
        else:
            _ffmpeg_concat(paths, str(dst))
        if not Path(dst).exists() or Path(dst).stat().st_size == 0:
            raise RuntimeError("stitched scene file khaali hai")
        dur = None
        try:
            out = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries",
                 "format=duration", "-of", "csv=p=0", str(dst)],
                capture_output=True, text=True, timeout=60)
            dur = float(out.stdout.strip())
        except Exception:
            dur = None
        _update_scene(scene_id, status="done", file_path=str(dst),
                      duration=dur)
        print(f"[jobs] scene {scene_id}: done", flush=True)
    except Exception as e:
        _update_scene(scene_id, status="failed",
                      error=f"Scene stitch fail ho gayi: {str(e)[:200]}")
        print(f"[jobs] scene {scene_id}: failed ({e})", flush=True)


def reset_stuck_jobs():
    """On startup, jobs left 'queued'/'generating' by a previous run can
    never complete (in-memory pool is gone). Mark them failed — no
    charge was ever taken, since charging happens only on success."""
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                conn.execute(
                    "UPDATE jobs SET status = 'failed',"
                    " error = 'Server restart ho gaya tha — dobara generate"
                    " karein' WHERE status IN ('queued', 'generating')")
                conn.execute(
                    "UPDATE scenes SET status = 'failed',"
                    " error = 'Server restart ho gaya tha' "
                    "WHERE status IN ('queued', 'generating')")
    finally:
        conn.close()
