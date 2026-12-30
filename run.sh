#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec ../.venv/bin/python -m zero_results serve --port "${PORT:-8000}"
