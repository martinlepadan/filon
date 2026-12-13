#!/usr/bin/env bash
# Starts the Filon server if needed, then opens it in the browser. Data: donnees/ or $FILON_DATA.
PORT="${VEILLE_PORT:-8787}"
URL="http://localhost:${PORT}"
DIR="$(cd "$(dirname "$0")" && pwd)"
if ! curl -fs "${URL}/api/ping" >/dev/null 2>&1; then
  nohup python3 "${DIR}/server.py" >"${DIR}/server.log" 2>&1 &
  for _ in $(seq 1 30); do
    curl -fs "${URL}/api/ping" >/dev/null 2>&1 && break
    sleep 0.2
  done
fi
xdg-open "${URL}/${1:-}" >/dev/null 2>&1 &   # $1: « ?fiche=o-12 » to open a card
