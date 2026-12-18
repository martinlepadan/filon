#!/usr/bin/env bash
# Starts the Filon server if needed, then opens it in the browser. Data: donnees/ or $FILON_DATA.
# $1: « ?fiche=o-12 » to open a card. The server's log goes to ~/.cache/filon/server.log, never into app/.
PORT="${VEILLE_PORT:-8787}"
URL="http://localhost:${PORT}"
DIR="$(cd "$(dirname "$0")" && pwd)"
LOGDIR="${XDG_CACHE_HOME:-$HOME/.cache}/filon"
LOG="${LOGDIR}/server.log"

ping() { python3 -c "import urllib.request,sys; urllib.request.urlopen(sys.argv[1], timeout=1)" "${URL}/api/ping" >/dev/null 2>&1; }

# Launched from the menu there is no terminal: say it with a notification too, when there is one
tell() {
  printf 'Filon : %s\n' "$1" >&2
  if command -v notify-send >/dev/null; then notify-send -a Filon "Filon ne s'ouvre pas" "$1" 2>/dev/null || true
  elif command -v osascript >/dev/null; then osascript -e "display notification \"${1//\"/}\" with title \"Filon\"" 2>/dev/null || true
  fi
}

# The usual browser: open (macOS), wslview (WSL), xdg-open (Linux), else Python's own webbrowser module
open_url() {
  if [ "$(uname -s)" = Darwin ]; then open "$1"
  elif grep -qi microsoft /proc/version 2>/dev/null && command -v wslview >/dev/null; then wslview "$1"
  elif command -v xdg-open >/dev/null; then xdg-open "$1"
  else python3 -m webbrowser -t "$1"
  fi
}

if ! ping; then
  mkdir -p "$LOGDIR"
  nohup python3 "${DIR}/server.py" >"$LOG" 2>&1 &
  pid=$!
  for _ in $(seq 1 30); do
    ping && break
    kill -0 "$pid" 2>/dev/null || break   # the server stopped: no use waiting
    sleep 0.2
  done
  if ! ping; then
    if grep -q "Address already in use" "$LOG" 2>/dev/null; then
      tell "le port ${PORT} est pris par un autre programme. Ferme-le, ou lance Filon avec VEILLE_PORT=8788."
    else
      tell "le serveur n'a pas démarré. Détail dans ${LOG}."
    fi
    exit 1
  fi
fi
open_url "${URL}/${1:-}" >/dev/null 2>&1 &
