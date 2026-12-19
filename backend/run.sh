#!/usr/bin/env bash
# Run the crc backend. Creates the venv on first run.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
    python3 -m venv .venv
fi

.venv/bin/pip install --quiet -r requirements.txt

HOST="${HOST:-127.0.0.1}" PORT="${PORT:-8000}" exec .venv/bin/python app.py
