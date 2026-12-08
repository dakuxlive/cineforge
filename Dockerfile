# Our Studio v2 — publish-ready container.
# Free hosts used: Render free tier (Docker web service, no card).
# FFmpeg is required for stitching; the Python deps are in requirements.txt.
# The server binds 0.0.0.0:$PORT (Render injects $PORT) and exposes /health.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    NO_PROXY=localhost,127.0.0.1 \
    no_proxy=localhost,127.0.0.1

WORKDIR /app

# FFmpeg (stitching) + curl (healthcheck tooling). No GPU needed.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY static/ ./static/

# State lives in files under jobs/ and test-output/. On Render's free tier
# the disk is EPHEMERAL: files survive only until the service restarts or
# redeploys. The app prunes finished jobs older than 7 days on startup and
# the UI tells visitors to download finished videos promptly.
RUN mkdir -p jobs test-output

EXPOSE 8124

# Render sets $PORT; default 8124 locally.
CMD ["sh", "-c", "exec python -m uvicorn app.server:app --host 0.0.0.0 --port ${PORT:-8124}"]
