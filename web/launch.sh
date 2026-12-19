#!/usr/bin/env bash
set -euo pipefail
# The bridge needs the project's dependencies; prefer its virtualenv over whatever python3 is on PATH.
if [[ -z "${WORLDMAX_PYTHON:-}" && -z "${PYTHON:-}" && -x "$PWD/.venv/bin/python" ]]; then
  export WORLDMAX_PYTHON="$PWD/.venv/bin/python"
fi
case "$*" in
  -h|--help)
    echo "Usage: ./worldmax web [--dev]    Start the local workspace (default http://127.0.0.1:4174)"
    exit 0 ;;
  --dev)
    if [[ ! -x web/node_modules/.bin/vite ]]; then (cd web && npm ci --no-audit --no-fund); fi
    cd web && exec node server.mjs --dev ;;
  "") ;;
  *) echo "Usage: ./worldmax web [--dev]" >&2; exit 2 ;;
esac
if [[ ! -f web/dist/index.html || web/package-lock.json -nt web/dist/index.html ]] ||
    [[ -n "$(find web/src web/public web/index.html web/vite.config.ts -newer web/dist/index.html -print -quit)" ]]; then
  echo "building the web app…"
  if [[ ! -x web/node_modules/.bin/vite || web/package-lock.json -nt web/node_modules/.package-lock.json ]]; then
    (cd web && npm ci --no-audit --no-fund)
  fi
  (cd web && npm run build)
fi
exec node web/server.mjs
