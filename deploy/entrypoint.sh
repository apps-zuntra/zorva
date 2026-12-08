#!/usr/bin/env bash
set -e
# Virtual audio: a null sink whose monitor is the default recording source.
pulseaudio --start --exit-idle-time=-1 --daemonize=yes || true
pactl load-module module-null-sink sink_name=zorva sink_properties=device.description=zorva || true
pactl set-default-sink zorva || true
pactl set-default-source zorva.monitor || true
exec xvfb-run -a --server-args="-screen 0 1280x800x24" \
  python -m uvicorn app.main:app --host "${APP_HOST:-0.0.0.0}" --port "${PORT:-${APP_PORT:-8000}}"
