"""ReelForge v3 live verification probe.

Order (never claim success without a real clip):
  1. Live site /health -> {"status":"ok"}
  2. Live site / (SPA) -> 200 and contains "ReelForge"
  3. Engine T2V control (4 s, this VM's venv python, `python -m app.engine`)
     -> VIDEO means the free GPU pool admitted a job; POOL_BUSY means the
     pool is empty (honest, not a failure — exit 2).
  4. Only if step 3 is VIDEO: full live-site path as a throwaway guest
     (register -> project -> generate 4 s -> poll job -> ffprobe the
     downloaded clip + check the ledger charged exactly 5 credits).
     Exit 0 only if a real clip came back from the LIVE site.

Usage:
  REELFORGE_URL=https://cineforge-production-24e57e1a.up.railway.app \
  VENV=~/workspace/video-tools/cineforge-v3/venv/bin/python \
  python3 tests/reelforge_probe.py
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get(
    "REELFORGE_URL",
    "https://cineforge-production-24e57e1a.up.railway.app").rstrip("/")
VENV = os.environ.get(
    "VENV", os.path.expanduser(
        "~/workspace/video-tools/cineforge-v3/venv/bin/python"))
ENGINE_DIR = os.path.expanduser("~/workspace/video-tools/cineforge-v3")
PROMPT = ("A photorealistic white lion in a white three-piece suit and gold "
          "aviator sunglasses sits on a golden throne in a grand hall, "
          "slowly turning his head, warm golden light")


def get(path, opener=None):
    req = urllib.request.Request(BASE + path)
    try:
        with (opener or urllib.request).urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def post_json(path, body, opener):
    data = json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        with opener.open(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


print("STEP 1: live /health")
s, b = get("/health")
print(f"  /health -> {s} {b[:80]}")
if s != 200 or '"ok"' not in b:
    print("VERDICT: SITE_DOWN")
    sys.exit(3)

print("STEP 2: live SPA")
s, b = get("/")
print(f"  / -> {s} len={len(b)} has ReelForge={'ReelForge' in b}")
if s != 200 or "ReelForge" not in b:
    print("VERDICT: SITE_BAD")
    sys.exit(3)

print("STEP 3: engine T2V control (4 s)")
out = "/tmp/reelforge_probe_t2v.mp4"
if os.path.exists(out):
    os.unlink(out)
r = subprocess.run(
    [VENV, "-m", "app.engine", "--prompt", PROMPT,
     "--out", out, "--seconds", "4"],
    cwd=ENGINE_DIR, capture_output=True, text=True, timeout=600)
print("  " + (r.stdout.strip().splitlines() or ["(no output)"])[-1])
if "POOL_BUSY" in r.stdout or r.returncode == 2:
    print("VERDICT: POOL_BUSY (free GPU pool empty — site is fine, "
          "generation will work when the pool refills)")
    sys.exit(2)
if "VIDEO" not in r.stdout or r.returncode != 0:
    print("VERDICT: ENGINE_ERROR")
    print(r.stdout[-500:])
    print(r.stderr[-500:])
    sys.exit(1)
print("  engine clip OK — pool is live, testing the full live-site path")

print("STEP 4: live-site guest generate (4 s, 5 credits)")
import http.cookiejar
cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(cj))
uname = "probe" + str(int(time.time()) % 100000)
s, b = post_json("/api/auth/register",
                 {"username": uname, "password": "probe-pass-123"}, opener)
print(f"  register -> {s}")
if s != 200:
    print("VERDICT: LIVE_REGISTER_FAILED", b[:200])
    sys.exit(1)
s, b = post_json("/api/projects", {}, opener)
proj = json.loads(b)["id"]
s, b = post_json(f"/api/projects/{proj}/generate", {
    "prompt": PROMPT, "mode": "text", "aspect": "16:9",
    "seconds": 4, "outputs": 1}, opener)
print(f"  generate -> {s} {b[:120]}")
if s != 202:
    print("VERDICT: LIVE_GENERATE_FAILED", b[:300])
    sys.exit(1)
job = json.loads(b)["job_id"]
status = None
for i in range(24):
    time.sleep(10)
    s, b = get(f"/api/projects/{proj}/jobs/{job}", opener)
    d = json.loads(b)
    status = d.get("status")
    print(f"  poll {i + 1}: {status} {(d.get('error') or '')[:80]}")
    if status in ("done", "pool_busy", "failed"):
        break
if status != "done":
    print(f"VERDICT: LIVE_JOB_{str(status).upper()} (pool drained mid-test "
          "or engine error — no clip from the live site yet)")
    sys.exit(2)
clip_id = d["clip_ids"][0]
s, b = get(f"/api/clips/{clip_id}", opener)
clip = json.loads(b)
print(f"  clip: {clip['seconds']}s {clip['aspect']} cost={clip['cost']}")
s, b = get("/api/credits", opener)
bal = json.loads(b)
print(f"  credits after: balance={bal.get('balance')} "
      f"(expect 45 = 50 - 5)")
# Download the clip and ffprobe it
req = urllib.request.Request(BASE + clip["url"])
with opener.open(req, timeout=120) as r, open("/tmp/reelforge_probe_live.mp4", "wb") as f:
    f.write(r.read())
r = subprocess.run(
    ["ffprobe", "-v", "error", "-show_entries",
     "format=duration:stream=width,height,codec_type",
     "-of", "json", "/tmp/reelforge_probe_live.mp4"],
    capture_output=True, text=True, timeout=60)
info = json.loads(r.stdout or "{}")
dur = float(info.get("format", {}).get("duration", 0))
print(f"  live clip on disk: {dur:.1f}s")
if dur < 3.5:
    print("VERDICT: LIVE_CLIP_TOO_SHORT")
    sys.exit(1)
if bal.get("balance") != 45:
    print("VERDICT: LIVE_CLIP_OK_BUT_CREDIT_MISMATCH "
          f"(balance={bal.get('balance')}, expected 45)")
    sys.exit(1)
print("VERDICT: LIVE_OK — real 4 s clip from the live site, 5 credits "
      "charged correctly")
sys.exit(0)
