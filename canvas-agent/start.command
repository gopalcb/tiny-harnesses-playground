#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:$HOME/.local/bin:$PATH"
unset VIRTUAL_ENV
uv sync --locked --no-dev
echo "Open http://127.0.0.1:2030/ when the server is ready. Control-C stops it."
exec .venv/bin/python -m backend
