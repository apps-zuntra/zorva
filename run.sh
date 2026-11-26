#!/usr/bin/env bash
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "Starting AI Meeting Bot..."
"$SCRIPT_DIR/.venv/bin/python" "$SCRIPT_DIR/run.py"

