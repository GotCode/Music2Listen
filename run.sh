#!/usr/bin/env bash
# Music2Listen launcher for macOS / Linux
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -q --upgrade -r requirements.txt
command -v ffmpeg >/dev/null || echo "WARNING: ffmpeg not found - install it (see README)."
python app.py
