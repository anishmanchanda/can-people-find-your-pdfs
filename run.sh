#!/bin/sh
# Makes a private Python environment on the first run, then opens the app on $PORT (8000 if unset).
set -eu
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; }
exec .venv/bin/python -m zero_results serve --port "${PORT:-8000}"
