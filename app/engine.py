"""ReelForge video engine (v3, fresh rebuild).

Calls the free video-generation Space behind the "Forge Standard" engine
display name and turns its 3 s beats into 4 s / 8 s clips, then stitches
clips into scenes (Scenebuilder).

Proven integration (measured 2026-12-09, see our-studio-v2/app/hf_generate.py
and our-studio/LESSONS-LEARNED.md — knowledge reused, code written fresh):

* Space "Lightricks/LTX-2.5", ONLY generation endpoint "/run".
  "/set_dims_from_image" is BROKEN via API — never called.
* Call args in order: (prompt, image_or_None, height, width,
  duration_seconds, seed, "conv", False, True, False) — decoder "conv",
  auto_len False, randomize_seed True, prompt enhancer OFF
  (do_enhance=False; ON fails the Space with a generic red "Error").
* Dimensions are ALWAYS 512x512 for the engine call. The Space's
  Width/Height sliders are min 512; anything smaller is rejected.
* Images are passed via gradio_client handle_file(), never a raw path.
* HF_TOKEN is read from os.environ at CALL time. Absent = anonymous
  (shares the guest pool). The token value is never logged or stored.
* NO_PROXY/no_proxy are set to "localhost,127.0.0.1" BEFORE creating
  the gradio Client (this VM's proxy breaks httpx otherwise).
* Timeout 300 s hard stop per attempt, poll every 5 s, max 2 tries.
* Quota detection: message contains "zerogpu" / "quota" / "exceeded your"
  (case-insensitive) -> PoolBusyError, stop immediately, no more tries.
* "Space returned no video" (empty outputs) is the pool-empty signal:
  PoolBusyError, NOT a generic error. A dropped job returns in ~1-10 s;
  an admitted job takes ~20-60 s.

Hard rules:
* Never fake a video. No placeholder / black / slideshow file is ever
  written and called a clip. Success is only claimed when a real video
  file exists on disk and passes verify_clip().
* No TTS / dubbing anywhere. No on-screen text in any clip (enforced by
  sanitize_prompt + the realism suffix).
* No IP spoofing, rotation, fake accounts or quota evasion of any kind.
* All file writes are atomic (temp file + os.replace).
* No Google branding or model names anywhere. Engine display name:
  "Forge Standard".

Public interface (the backend codes against exactly this):
    PoolBusyError, EngineError
    sanitize_prompt (re-exported from app.prompt)
    generate_beat(prompt, image_path, dst_path, duration=3.0) -> str
    extract_last_frame(video_path, out_path) -> str
    generate_clip(prompt, image_path, seconds, aspect, workdir) -> str
    stitch_clips(clip_paths, dst_path) -> str
    verify_clip(path) -> dict
    thumbnail(path, out_path) -> str
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from .prompt import REALISM_SUFFIX, sanitize_prompt  # noqa: F401  (re-exported)

ENGINE_DISPLAY_NAME = "Forge Standard"
SPACE = "Lightricks/LTX-2.5"
API = "/run"

ENGINE_WIDTH = 512
ENGINE_HEIGHT = 512
BEAT_DURATION = 3.0
MAX_TRIES_PER_BEAT = 2
ATTEMPT_TIMEOUT_S = 300
POLL_INTERVAL_S = 5
FPS = 24
MAX_SCENE_CLIPS = 10

_LOG_PREFIX = "[ReelForge engine]"


class PoolBusyError(RuntimeError):
    """The free GPU pool refused the job. Caller shows
    "GPU pool busy, try again later" and charges NOTHING."""


class EngineError(RuntimeError):
    """Any other engine failure."""


def _log(msg: str) -> None:
    print(f"{_LOG_PREFIX} {msg}", flush=True)


def _is_pool_busy_message(msg: str) -> bool:
    m = (msg or "").lower()
    return "zerogpu" in m or "quota" in m or "exceeded your" in m


def _apply_no_proxy() -> None:
    # This VM's proxy breaks httpx; set before creating the Client.
    os.environ["NO_PROXY"] = "localhost,127.0.0.1"
    os.environ["no_proxy"] = "localhost,127.0.0.1"


def _atomic_replace(tmp_path: str, dst_path: str) -> str:
    os.replace(tmp_path, dst_path)
    return dst_path


def _tmp_path(dst_path: str) -> str:
    """Temp sibling of dst_path that KEEPS dst_path's extension, so
    ffmpeg can infer the output format from the filename."""
    stem, ext = os.path.splitext(dst_path)
    return f"{stem}.tmp-{random.randint(0, 999999):06d}{ext}"


def _run(cmd: list[str], timeout: int, what: str) -> subprocess.CompletedProcess:
    """Run an ffmpeg/ffprobe command; raise EngineError on failure."""
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise EngineError(f"{what} timed out after {timeout}s")
    if out.returncode != 0:
        detail = (out.stderr or "").strip()[-300:]
        raise EngineError(f"{what} failed: {detail}")
    return out


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------

def _save_output(outs, dst_path: str) -> str:
    """Move the Space's returned video into dst_path (temp + rename, so
    a reader never sees a partial file). Empty outputs mean the pool
    dropped the job -> PoolBusyError. Returns dst_path."""
    if not outs:
        raise PoolBusyError("Space returned no video (free GPU pool is busy)")
    src = outs[0]
    if isinstance(src, (list, tuple)):
        src = src[0]
    if isinstance(src, dict):
        src = src.get("path") or src.get("url")
    if not src:
        raise PoolBusyError("Space returned no video (free GPU pool is busy)")
    tmp = _tmp_path(dst_path)
    try:
        if isinstance(src, str) and src.startswith("http"):
            req = urllib.request.Request(
                src, headers={"User-Agent": "ReelForge/3.0"})
            with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
        elif isinstance(src, str) and os.path.exists(src):
            shutil.copyfile(src, tmp)
        else:
            raise EngineError(f"Space returned an unusable video path: {str(src)[:200]!r}")
        if os.path.getsize(tmp) == 0:
            raise PoolBusyError("Space returned an empty video file (free GPU pool is busy)")
    except (PoolBusyError, EngineError):
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    except Exception as e:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise EngineError(f"could not save generated video: {str(e)[:200]}")
    return _atomic_replace(tmp, dst_path)


def generate_beat(prompt: str, image_path: str | None, dst_path: str,
                  duration: float = BEAT_DURATION) -> str:
    """Generate ONE beat (default 3.0 s) at 512x512 via the Space.

    image_path is the reference picture for image-to-video, or None for
    text-to-video. The prompt is sanitized first (dirty prompts never
    reach the model). Returns dst_path. Raises PoolBusyError if the free
    GPU pool refused the job (stop immediately, charge nothing) and
    EngineError after max tries of any other failure. Refuses zero-byte
    files; every write is temp + os.replace.
    """
    clean_prompt, error = sanitize_prompt(prompt)
    if error is not None:
        raise EngineError(error)
    if image_path is not None and not os.path.exists(image_path):
        raise EngineError(f"reference image not found: {image_path}")

    token = os.environ.get("HF_TOKEN") or None  # read at call time
    last_error = "Space returned no video"
    for attempt in range(1, MAX_TRIES_PER_BEAT + 1):
        seed = random.randint(1, 2 ** 31 - 1)
        _log(f"beat attempt {attempt}/{MAX_TRIES_PER_BEAT}: seed={seed} "
             f"{duration}s {ENGINE_WIDTH}x{ENGINE_HEIGHT} "
             f"image={'yes' if image_path else 'no'} "
             f"token={'set' if token else 'anonymous'}")
        try:
            _apply_no_proxy()
            try:
                from gradio_client import Client, handle_file
            except ImportError:
                raise EngineError("gradio_client is not installed (pip install gradio_client==2.7.2)")
            client = Client(SPACE, token=token, verbose=False)
            img = handle_file(image_path) if image_path else None
            job = client.submit(clean_prompt, img, ENGINE_HEIGHT, ENGINE_WIDTH,
                                float(duration), seed, "conv", False, True,
                                False, api_name=API)
            deadline = time.monotonic() + ATTEMPT_TIMEOUT_S
            while not job.done():
                if time.monotonic() > deadline:
                    raise TimeoutError(
                        f"generation timed out after {ATTEMPT_TIMEOUT_S}s")
                time.sleep(POLL_INTERVAL_S)
            try:
                outs = job.outputs()
            except Exception as e:
                if _is_pool_busy_message(str(e)):
                    raise PoolBusyError(str(e)[:300])
                raise
            saved = _save_output(outs, dst_path)
            _log(f"beat saved: {saved}")
            return saved
        except PoolBusyError:
            raise
        except Exception as e:
            last_error = str(e)[:300]
            _log(f"beat attempt {attempt} failed: {last_error}")
            if _is_pool_busy_message(last_error):
                raise PoolBusyError(last_error)
            if attempt == MAX_TRIES_PER_BEAT:
                raise EngineError(
                    f"Space returned no video after {MAX_TRIES_PER_BEAT} tries "
                    f"(last error: {last_error})")
    raise EngineError(last_error)


# ---------------------------------------------------------------------------
# ffmpeg helpers
# ---------------------------------------------------------------------------

def _probe(path: str) -> dict:
    """ffprobe a media file. Raises EngineError if unreadable."""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        raise EngineError(f"file missing or empty: {path}")
    out = _run(["ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-show_entries", "stream=codec_type,width,height",
                "-of", "json", path],
               timeout=60, what=f"ffprobe {path}")
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        raise EngineError(f"ffprobe returned unreadable output for {path}")


def _probe_streams(path: str) -> tuple[int | None, int | None, bool, bool]:
    """Return (width, height, has_video, has_audio) for a file."""
    info = _probe(path)
    width = height = None
    has_video = has_audio = False
    for stream in info.get("streams", []):
        if stream.get("codec_type") == "video":
            has_video = True
            width = stream.get("width")
            height = stream.get("height")
        elif stream.get("codec_type") == "audio":
            has_audio = True
    return width, height, has_video, has_audio


def extract_last_frame(video_path: str, out_path: str) -> str:
    """Grab the last frame of a beat video as a JPEG (the reference
    picture for the next beat). Returns out_path."""
    _probe(video_path)  # raises EngineError if unreadable
    tmp = _tmp_path(out_path)
    try:
        _run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.1",
              "-i", video_path, "-frames:v", "1", "-q:v", "3", tmp],
             timeout=120, what="extract last frame")
    except EngineError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    if not os.path.exists(tmp) or os.path.getsize(tmp) == 0:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise EngineError(f"could not grab last frame from {video_path}")
    return _atomic_replace(tmp, out_path)


def _concat_videos(paths: list[str], dst_path: str,
                   out_w: int, out_h: int,
                   extra_video_filter: str = "",
                   trim_seconds: float | None = None) -> str:
    """Concat N videos with the ffmpeg concat filter (re-encode).

    Every input is normalized to out_w x out_h @ 24 fps, yuv420p; inputs
    without an audio stream get a silent track so the concat filter sees
    identical stream layouts. H.264 + AAC. Optional extra_video_filter
    is applied to the concatenated video (e.g. crop + scale); optional
    trim_seconds trims the output with -t. Atomic write.
    """
    if not paths:
        raise EngineError("nothing to stitch: empty clip list")
    has_audio = []
    for p in paths:
        _, _, hv, ha = _probe_streams(p)
        if not hv:
            raise EngineError(f"no video stream in {p}")
        has_audio.append(ha)

    cmd: list[str] = ["ffmpeg", "-y", "-v", "error"]
    for p in paths:
        cmd += ["-i", p]
    need_silence = not all(has_audio)
    silence_idx = len(paths) if need_silence else -1
    if need_silence:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]

    filters: list[str] = []
    v_labels, a_labels = [], []
    for i in range(len(paths)):
        filters.append(
            f"[{i}:v]fps={FPS},scale={out_w}:{out_h},setsar=1,"
            f"format=yuv420p[v{i}]")
        if has_audio[i]:
            filters.append(f"[{i}:a]aresample=48000[a{i}]")
        else:
            filters.append(f"[{silence_idx}:a]aresample=48000[a{i}]")
        v_labels.append(f"[v{i}]")
        a_labels.append(f"[a{i}]")
    n = len(paths)
    concat_inputs = "".join(
        f"{v}{a}" for v, a in zip(v_labels, a_labels))
    filters.append(f"{concat_inputs}concat=n={n}:v=1:a=1[vc][a]")
    if extra_video_filter:
        filters.append(f"[vc]{extra_video_filter}[vout]")
        video_out = "[vout]"
    else:
        video_out = "[vc]"

    cmd += ["-filter_complex", ";".join(filters),
            "-map", video_out, "-map", "[a]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart"]
    if trim_seconds is not None:
        cmd += ["-t", str(trim_seconds)]
    tmp = _tmp_path(dst_path)
    cmd.append(tmp)
    try:
        _run(cmd, timeout=600, what="ffmpeg concat")
    except EngineError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    if not os.path.exists(tmp) or os.path.getsize(tmp) == 0:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise EngineError("stitch produced an empty file")
    return _atomic_replace(tmp, dst_path)


# ---------------------------------------------------------------------------
# Clips and scenes
# ---------------------------------------------------------------------------

def generate_clip(prompt: str, image_path: str | None, seconds: int,
                  aspect: str, workdir: str) -> str:
    """Build one clip of `seconds` (4 or 8) at `aspect` ("16:9" or "9:16").

    8 s = 3 beats of 3.0 s (9 s total, trimmed to 8.0 s);
    4 s = 2 beats (6 s, trimmed to 4.0 s). Beat 1 uses image_path (or
    None for text-to-video); beats 2+ use the previous beat's last frame
    so the shot continues. Beats are stitched at 512x512, then cropped
    to aspect and scaled up to 720p on the long edge
    (16:9 -> 1280x720; 9:16 -> 720x1280), 24 fps, H.264 + AAC (the
    model's audio if present, else a silent track).

    Returns the final clip path (workdir/clip.mp4). Raises PoolBusyError
    if ANY beat is pool-busy (stops immediately, partial beats deleted,
    charge nothing — the backend handles charging). Beat files are
    cleaned up after a successful stitch; only the final clip remains.
    """
    if seconds not in (4, 8):
        raise EngineError(f"unsupported clip length: {seconds} (only 4 or 8)")
    if aspect not in ("16:9", "9:16"):
        raise EngineError(f"unsupported aspect: {aspect} (only 16:9 or 9:16)")
    clean_prompt, error = sanitize_prompt(prompt)
    if error is not None:
        raise EngineError(error)
    os.makedirs(workdir, exist_ok=True)

    n_beats = 3 if seconds == 8 else 2
    beat_paths: list[str] = []
    frame_paths: list[str] = []
    final_path = os.path.join(workdir, "clip.mp4")
    try:
        current_image = image_path
        for i in range(n_beats):
            beat_path = os.path.join(workdir, f"beat-{i + 1}.mp4")
            _log(f"clip beat {i + 1}/{n_beats} ({ENGINE_DISPLAY_NAME})")
            generate_beat(clean_prompt, current_image, beat_path,
                          duration=BEAT_DURATION)
            beat_paths.append(beat_path)
            if i < n_beats - 1:
                frame_path = os.path.join(workdir, f"frame-{i + 1}.jpg")
                extract_last_frame(beat_path, frame_path)
                frame_paths.append(frame_path)
                current_image = frame_path

        if aspect == "16:9":
            extra = ("crop=512:288:(iw-512)/2:(ih-288)/2,scale=1280:720")
        else:
            extra = ("crop=288:512:(iw-288)/2:(ih-512)/2,scale=720:1280")
        _concat_videos(beat_paths, final_path, ENGINE_WIDTH, ENGINE_HEIGHT,
                       extra_video_filter=extra,
                       trim_seconds=float(seconds))
        _log(f"clip ready: {final_path}")
        return final_path
    finally:
        for p in beat_paths + frame_paths:
            try:
                if os.path.exists(p):
                    os.unlink(p)
            except OSError:
                pass


def stitch_clips(clip_paths: list[str], dst_path: str) -> str:
    """Scenebuilder stitch — ffmpeg concat of up to 10 clips into one file.

    Re-encodes to 1280x720 if the inputs are 16:9, 720x1280 if 9:16.
    Refuses mixed aspects with EngineError. Returns dst_path."""
    if not clip_paths:
        raise EngineError("nothing to stitch: empty clip list")
    if len(clip_paths) > MAX_SCENE_CLIPS:
        raise EngineError(
            f"too many clips for one scene: {len(clip_paths)} (max {MAX_SCENE_CLIPS})")
    aspects: set[str] = set()
    for p in clip_paths:
        w, h, hv, _ = _probe_streams(p)
        if not hv or not w or not h:
            raise EngineError(f"no video stream in {p}")
        aspects.add("16:9" if w >= h else "9:16")
    if len(aspects) > 1:
        raise EngineError(
            f"cannot stitch mixed aspects in one scene: {sorted(aspects)}")
    aspect = aspects.pop()
    out_w, out_h = (1280, 720) if aspect == "16:9" else (720, 1280)
    _log(f"stitching {len(clip_paths)} clips ({aspect}) -> {dst_path}")
    result = _concat_videos(list(clip_paths), dst_path, out_w, out_h)
    _log(f"scene ready: {result}")
    return result


# ---------------------------------------------------------------------------
# Verification and thumbnails
# ---------------------------------------------------------------------------

def verify_clip(path: str) -> dict:
    """Verify a clip before it is ever charged for.

    ffprobe (duration, width, height, streams) + blackdetect over the
    whole file. Returns {duration, width, height, has_video, has_audio,
    black_ratio, black_duration}. Raises EngineError if the file is
    missing, zero-byte or unreadable. A clip that fails verification
    must NEVER be charged.
    """
    info = _probe(path)  # raises EngineError if missing/empty/unreadable
    width, height, has_video, has_audio = _probe_streams(path)
    if not has_video:
        raise EngineError(f"no video stream in {path}")
    try:
        duration = float(info.get("format", {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration <= 0:
        raise EngineError(f"unreadable duration in {path}")

    out = _run(["ffmpeg", "-v", "info", "-i", path,
                "-vf", "blackdetect=d=0.1:pic_th=0.98:pix_th=0.10",
                "-an", "-f", "null", "-"],
               timeout=300, what=f"blackdetect {path}")
    black_duration = 0.0
    for m in re.finditer(r"black_duration:([0-9.]+)", out.stderr or ""):
        try:
            black_duration += float(m.group(1))
        except ValueError:
            pass
    black_ratio = max(0.0, min(1.0, black_duration / duration)) if duration else 0.0
    return {
        "duration": round(duration, 3),
        "width": width,
        "height": height,
        "has_video": has_video,
        "has_audio": has_audio,
        "black_ratio": round(black_ratio, 4),
        "black_duration": round(black_duration, 3),
    }


def thumbnail(path: str, out_path: str) -> str:
    """One JPEG frame at 1 s, 320 px wide. Returns out_path."""
    _probe(path)  # raises EngineError if unreadable
    tmp = _tmp_path(out_path)
    try:
        _run(["ffmpeg", "-y", "-v", "error", "-ss", "1", "-i", path,
              "-frames:v", "1", "-vf", "scale=320:-1", "-q:v", "3", tmp],
             timeout=120, what="thumbnail")
    except EngineError:
        # Clip shorter than 1 s (or seek failed): fall back to first frame.
        if os.path.exists(tmp):
            os.unlink(tmp)
        tmp = _tmp_path(out_path)
        _run(["ffmpeg", "-y", "-v", "error", "-i", path,
              "-frames:v", "1", "-vf", "scale=320:-1", "-q:v", "3", tmp],
             timeout=120, what="thumbnail (first frame)")
    if not os.path.exists(tmp) or os.path.getsize(tmp) == 0:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise EngineError(f"could not make thumbnail for {path}")
    return _atomic_replace(tmp, out_path)


# ---------------------------------------------------------------------------
# CLI smoke test
# ---------------------------------------------------------------------------

def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="app.engine",
        description="ReelForge video engine smoke test (Forge Standard).")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--image", default=None)
    parser.add_argument("--seconds", type=int, default=4, choices=[4, 8])
    parser.add_argument("--aspect", default="16:9", choices=["16:9", "9:16"])
    args = parser.parse_args(argv)

    workdir = tempfile.mkdtemp(prefix="reelforge-")
    try:
        final = generate_clip(args.prompt, args.image, args.seconds,
                              args.aspect, workdir)
        os.replace(final, args.out)
        info = verify_clip(args.out)
        print(f"VIDEO {args.out} {info['duration']}s", flush=True)
        return 0
    except PoolBusyError as e:
        print(f"POOL_BUSY {e}", flush=True)
        return 2
    except EngineError as e:
        print(f"ERROR {e}", flush=True)
        return 1
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(_main())
