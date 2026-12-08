# Backend image for Zorva (FastAPI + Playwright bot + Whisper).
# UNTESTED on a real host: see DEPLOY.md, "Known risk: audio capture on Linux".
FROM mcr.microsoft.com/playwright/python:v1.60.0-jammy

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 DEBIAN_FRONTEND=noninteractive \
    APP_HOST=0.0.0.0 APP_PORT=8000 DATA_DIR=/data \
    DATABASE_URL=sqlite:////data/meetings.db \
    CHROME_USER_DATA_DIR=/data/browser_profile

# xvfb: the bot launches a (non-headless) Chrome window, so give it a virtual display.
# pulseaudio + portaudio: a virtual sink the bot's browser plays into and we record from.
RUN apt-get update && apt-get install -y --no-install-recommends \
      xvfb pulseaudio pulseaudio-utils portaudio19-dev libasound2-dev ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/zorva
COPY requirements.txt .
# playwright is already in the base image at the matching version
RUN pip install -r requirements.txt && pip install pyaudio

COPY app ./app
COPY frontend ./frontend
COPY run.py .
COPY deploy/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && mkdir -p /data

VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD curl -fsS http://127.0.0.1:8000/health || exit 1
ENTRYPOINT ["/entrypoint.sh"]
