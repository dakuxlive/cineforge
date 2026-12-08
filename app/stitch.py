"""FFmpeg stitching: join beat clips into one 15-30s scene video.

All beats are re-encoded to one common format (24 fps, yuv420p, h264 +
AAC audio) so the join is frame-accurate and audio stays in sync. A beat
that failed simply is not in the list - one bad beat never kills the scene.
"""

import json
import subprocess

FFMPEG = "/usr/bin/ffprobe"
FFMPEG_BIN = "/usr/bin/ffmpeg"


def probe(path: str) -> dict:
    """ffprobe a file: duration, resolution, streams. Raises on bad file."""
    out = subprocess.run(
        [FFMPEG, "-v", "error", "-show_entries",
         "format=duration,size",
         "-show_entries", "stream=codec_type,codec_name,width,height,r_frame_rate",
         "-of", "json", path],
        capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {out.stderr[:300]}")
    d = json.loads(out.stdout)
    info = {"duration": float(d["format"]["duration"]),
            "size": int(d["format"]["size"]),
            "video": None, "audio": False, "width": None, "height": None}
    for s in d.get("streams", []):
        if s.get("codec_type") == "video":
            info["video"] = s.get("codec_name")
            info["width"] = s.get("width")
            info["height"] = s.get("height")
        if s.get("codec_type") == "audio":
            info["audio"] = True
    return info


def stitch_clips(clips: list, out_path: str) -> dict:
    """Join clips (in order) into one video. Returns probe info of output.

    Uses the concat filter with re-encode, so mixed sizes/fps still join
    cleanly and audio is resampled to 48kHz AAC.
    """
    if len(clips) < 1:
        raise ValueError("Nothing to stitch: no finished beats.")
    if len(clips) == 1:
        # Single beat: just normalize it to the scene format.
        cmd = [FFMPEG_BIN, "-y", "-v", "error", "-i", clips[0],
               "-vf", "fps=24,format=yuv420p", "-r", "24",
               "-c:v", "libx264", "-crf", "20", "-preset", "veryfast",
               "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
               "-movflags", "+faststart", out_path]
    else:
        n = len(clips)
        inputs = []
        for c in clips:
            inputs += ["-i", c]
        filt = "".join(
            f"[{i}:v]fps=24,scale=512:512:force_original_aspect_ratio=decrease,"
            f"pad=512:512:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[v{i}];"
            f"[{i}:a]aresample=48000[a{i}];" for i in range(n))
        filt += "".join(f"[v{i}][a{i}]" for i in range(n))
        filt += f"concat=n={n}:v=1:a=1[v][a]"
        cmd = [FFMPEG_BIN, "-y", "-v", "error"] + inputs + [
            "-filter_complex", filt, "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-crf", "20", "-preset", "veryfast",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", out_path]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg stitch failed: {r.stderr[-800:]}")
    info = probe(out_path)
    info["beats"] = len(clips)
    return info
