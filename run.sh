#!/bin/bash
# Start Our Studio v2 (per-visitor browser-side generation) on http://0.0.0.0:$PORT
# No login, no credits. The server only serves the UI, receives finished
# beat clips and stitches them with FFmpeg - it never calls Hugging Face.
# Generation happens in each visitor's own browser (static/generate.js).
# Port: $PORT or 8124. Host: $HOST or 0.0.0.0 (publish-ready).
set -e
cd "$(dirname "$0")"
export NO_PROXY="localhost,127.0.0.1"
export no_proxy="localhost,127.0.0.1"
PORT="${PORT:-8124}"
HOST="${HOST:-0.0.0.0}"
exec /home/hatch/workspace/video-tools/venv/bin/python -m uvicorn app.server:app --host "$HOST" --port "$PORT"
