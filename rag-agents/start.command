#!/bin/sh
# One local origin for the existing Angular app and the document API.
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:$HOME/.local/bin:$PATH"
(
  cd ../profile
  if [ ! -x node_modules/.bin/ng ]; then npm ci; fi
  npm run build:local
)
unset VIRTUAL_ENV
uv sync --locked --python 3.13
echo "Open http://127.0.0.1:8010/rag-agents/ when the API is ready. Control-C stops it."
exec .venv/bin/python -m backend
