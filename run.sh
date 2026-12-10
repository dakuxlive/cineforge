#!/bin/bash
# Start ReelForge v3 locally on http://0.0.0.0:$PORT
# Flow-style video app: login + credits ledger + server-side generation
# (Forge Standard engine, LTX-2.5 Space). Admin users hassan + muse are
# seeded from ADMIN_PASSWORD; guests get 50 free credits/day.
# Port: $PORT or 8124. Host: $HOST or 0.0.0.0.
set -e
cd "$(dirname "$0")"
export NO_PROXY="localhost,127.0.0.1"
export no_proxy="localhost,127.0.0.1"
PORT="${PORT:-8124}"
HOST="${HOST:-0.0.0.0}"
if [ -x "./venv/bin/python" ]; then
  PY="./venv/bin/python"
elif [ -x "$HOME/workspace/video-tools/venv/bin/python" ]; then
  PY="$HOME/workspace/video-tools/venv/bin/python"
else
  PY="python3"
fi
exec "$PY" -m uvicorn app.server:app --host "$HOST" --port "$PORT"
