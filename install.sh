#!/usr/bin/env bash
# Installe Filon pour l'utilisateur courant : vérifie ce qui est nécessaire, crée le dossier
# de données et ajoute Filon au menu des applications (Linux). Rien n'est installé ailleurs
# que dans ce dossier et dans ~/.local/share/applications.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

say() { printf '%s\n' "$*"; }
ok() { printf '  ✓ %s\n' "$*"; }
warn() { printf '  · %s\n' "$*"; }

say "Filon : vérifications"
if ! command -v python3 >/dev/null; then say "  ✗ python3 est introuvable : installe Python 3.10 ou plus récent."; exit 1; fi
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
  say "  ✗ Python $(python3 -c 'import platform; print(platform.python_version())') : il faut la version 3.10 ou plus récente."; exit 1
fi
ok "Python $(python3 -c 'import platform; print(platform.python_version())')"

NATIVE=0
if python3 -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); gi.require_version("WebKit", "6.0"); from gi.repository import Adw, Gtk, WebKit' 2>/dev/null; then
  NATIVE=1; ok "fenêtre native disponible (GTK 4, libadwaita, WebKitGTK 6)"
else
  warn "pas de fenêtre native (il faut python3-gi, gir1.2-adw-1 et gir1.2-webkit-6.0) : Filon s'ouvrira dans le navigateur"
fi
command -v pdftotext >/dev/null && ok "pdftotext : le texte d'un CV en PDF sera lu" || warn "pdftotext absent (paquet poppler-utils) : pour un CV en PDF, il faudra coller son texte"
command -v notify-send >/dev/null && ok "notify-send : notifications de bureau" || warn "notify-send absent (paquet libnotify-bin) : pas de notifications"

DATA="${FILON_DATA:-$DIR/donnees}"
mkdir -p "$DATA"
ok "dossier de données : $DATA (jamais envoyé dans git)"

# Exec of a .desktop file: each argument in double quotes (the folder may hold spaces), and the data
# folder passed on when it is not the default one
q() { printf '"%s"' "$(printf '%s' "$1" | sed -e 's/[\\"`$]/\\\\&/g')"; }
ENV=""
if [ -n "${FILON_DATA:-}" ]; then ENV="env $(q "FILON_DATA=$(cd "$DATA" && pwd)") "; fi
if [ "$NATIVE" = 1 ]; then EXEC="$ENV$(q "$(command -v python3)") $(q "$DIR/app/fenetre.py")"; else EXEC="$ENV$(q "$DIR/app/launch.sh")"; fi
BROWSER_EXEC="$ENV$(q "$DIR/app/launch.sh")"
mkdir -p "$APPS"
if [ -f "$APPS/filon.desktop" ]; then cp "$APPS/filon.desktop" "$APPS/filon.desktop.bak"; warn "ancien raccourci gardé dans filon.desktop.bak"; fi
cat > "$APPS/filon.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Filon
Comment=Suivre ses candidatures de stage
Exec=$EXEC
Icon=$DIR/app/icon.svg
Terminal=false
Categories=Office;
StartupWMClass=io.filon.Filon
StartupNotify=true
SingleMainWindow=true
Actions=navigateur;

[Desktop Action navigateur]
Name=Ouvrir dans le navigateur
Exec=$BROWSER_EXEC
DESKTOP
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" >/dev/null 2>&1 || true
ok "Filon est dans le menu des applications"

say ""
say "Pour commencer : lance Filon depuis le menu (ou : $EXEC)."
say "Au premier lancement, Filon te demande ton CV et ce que tu cherches."
say "Pour que des offres arrivent toutes seules, installe la veille : voir veille/LISEZMOI.md."
