"""Tiny JSON job store. One file per scene job under jobs/.

CONCURRENCY (fixed 2026-12-06, after the 10-browser test proved the race):
beats of one job now generate in PARALLEL, so several requests can
load-modify-save the SAME job file at the same moment. A plain
write_text is not atomic: two interleaved writes tore a job file
(extra "}" appended) and the job became unreadable ("Internal Server
Error" on load). So:
- every save is atomic: write a temp file in the same directory, then
  os.replace() it into place (a rename is atomic - a reader sees the
  old complete file or the new complete file, never a torn one);
- every load-modify-save goes through update_job(), which holds one
  lock for the whole read-modify-write, so a concurrent update cannot
  be lost either.
"""

import json
import os
import threading
import time
import uuid
from pathlib import Path

# Serializes all job-file read-modify-write cycles in this process.
_lock = threading.RLock()


def new_job_id() -> str:
    return uuid.uuid4().hex[:12]


def job_path(jobs_dir: Path, job_id: str) -> Path:
    return Path(jobs_dir) / f"{job_id}.json"


def atomic_write_text(path: Path, text: str) -> None:
    """Write text atomically: temp file + rename. Readers never see a
    torn file, even if the process dies mid-write."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{uuid.uuid4().hex[:8]}")
    tmp.write_text(text)
    os.replace(tmp, path)


def save_job(jobs_dir: Path, job: dict) -> None:
    jobs_dir = Path(jobs_dir)
    jobs_dir.mkdir(parents=True, exist_ok=True)
    job["updated_at"] = time.time()
    with _lock:
        atomic_write_text(job_path(jobs_dir, job["id"]),
                          json.dumps(job, indent=2))


def load_job(jobs_dir: Path, job_id: str):
    p = job_path(jobs_dir, job_id)
    if not p.exists():
        return None
    return json.loads(p.read_text())


def update_job(jobs_dir: Path, job_id: str, mutate):
    """Atomically load a job, apply mutate(job), save it back.

    mutate(job) may return a value, which is returned here (e.g. the
    updated beat); if it returns None, the job itself is returned.
    Returns None when the job does not exist. Any exception from mutate
    aborts the save and propagates (the lock is always released).
    Use this for EVERY mutation of a job so parallel beats of one job
    cannot lose each other's updates or tear the file.
    """
    with _lock:
        job = load_job(jobs_dir, job_id)
        if not job:
            return None
        result = mutate(job)
        job["updated_at"] = time.time()
        atomic_write_text(job_path(Path(jobs_dir), job_id),
                          json.dumps(job, indent=2))
        return job if result is None else result


def list_jobs(jobs_dir: Path) -> list:
    jobs_dir = Path(jobs_dir)
    out = []
    for p in sorted(jobs_dir.glob("*.json"), key=lambda x: x.stat().st_mtime,
                    reverse=True):
        if p.name in ("quota.json", "server_proof.json"):
            continue
        try:
            job = json.loads(p.read_text())
        except Exception:
            continue
        if not isinstance(job, dict) or "beats" not in job:
            continue  # not a scene job (e.g. a proof/counters file)
        out.append(job)
    return out


def create_job(jobs_dir: Path, title: str, setting: str, beats: list) -> dict:
    job = {
        "id": new_job_id(),
        "title": title,
        "setting": setting,
        "status": "created",          # created | generating | stitching | done | partial | failed
        "created_at": time.time(),
        "updated_at": time.time(),
        "beats": [
            {"index": b["index"], "action": b["action"],
             "dialogue": b["dialogue"], "prompt": b["prompt"],
             "status": "pending",     # pending | generating | uploading | done | failed
             "file": None, "error": None, "seconds": None}
            for b in beats
        ],
        "output": None,              # stitched video info
        "error": None,
    }
    save_job(jobs_dir, job)
    return job
