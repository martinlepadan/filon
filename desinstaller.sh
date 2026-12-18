#!/usr/bin/env bash
# Retire Filon du menu et efface ce que la fenêtre et le lanceur écrivent hors de ce dossier.
# Tes données (donnees/, ou le dossier de FILON_DATA) et le code restent : supprime-les toi-même
# si tu veux tout effacer. Rien ne demande sudo.
#   ./desinstaller.sh        demande confirmation
#   ./desinstaller.sh -y     sans question
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
TARGETS=(
  "$APPS/filon.desktop"
  "$APPS/filon.desktop.bak"
  "${XDG_DATA_HOME:-$HOME/.local/share}/filon"    # storage of the window (the theme chosen)
  "${XDG_CACHE_HOME:-$HOME/.cache}/filon"         # cache of the window, log of the server
  "${XDG_CONFIG_HOME:-$HOME/.config}/filon"       # size and zoom of the window
)

say() { printf '%s\n' "$*"; }

found=()
for t in "${TARGETS[@]}"; do [ -e "$t" ] && found+=("$t"); done
if [ "${#found[@]}" -eq 0 ]; then
  say "Rien à retirer : Filon n'est pas dans le menu et la fenêtre n'a rien laissé."
else
  say "Filon : seront supprimés"
  for t in "${found[@]}"; do say "  $t"; done
  if [ "${1:-}" != "-y" ]; then
    read -r -p "Continuer ? [o/N] " answer || answer=""
    case "$answer" in o|O|oui|Oui|y|Y) ;; *) say "Rien n'a été supprimé."; exit 0 ;; esac
  fi
  rm -rf -- "${found[@]}"
  if command -v update-desktop-database >/dev/null; then update-desktop-database "$APPS" >/dev/null 2>&1 || true; fi
  say "  ✓ Filon est retiré du menu, et ce que la fenêtre avait écrit est effacé."
fi

# A server started by the launcher keeps running in the background until the session ends
PORT="${VEILLE_PORT:-8787}"
if python3 -c "import urllib.request,sys; urllib.request.urlopen(sys.argv[1], timeout=1)" "http://localhost:${PORT}/api/ping" >/dev/null 2>&1; then
  say "  · Filon tourne encore sur http://localhost:${PORT} : ferme sa fenêtre, ou arrête « python3 app/server.py »."
fi
say "Tes données sont gardées : ${FILON_DATA:-$DIR/donnees}"
