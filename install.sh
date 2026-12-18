#!/usr/bin/env bash
# Installe Filon pour l'utilisateur courant (Linux) : vérifie ce qui est nécessaire, crée le dossier
# de données et ajoute Filon au menu des applications. Rien n'est installé pour tout le système, et
# aucune commande ne demande sudo. Ce qui est écrit hors de ce dossier :
#   ~/.local/share/applications/filon.desktop   l'entrée du menu (et filon.desktop.bak, l'ancienne)
# puis, à l'usage, par la fenêtre et le lanceur :
#   ~/.local/share/filon/   le stockage de la fenêtre (le thème choisi)
#   ~/.cache/filon/         le cache de la fenêtre, le journal du serveur
#   ~/.config/filon/        la taille et le zoom de la fenêtre
# ./desinstaller.sh retire tout cela, et garde tes données.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

say() { printf '%s\n' "$*"; }
ok() { printf '  ✓ %s\n' "$*"; }
warn() { printf '  · %s\n' "$*"; }

if [ "$(id -u)" -eq 0 ]; then say "Lance install.sh sans sudo : Filon s'installe pour toi seul, et tes données doivent t'appartenir."; exit 1; fi

say "Filon : vérifications"
if ! command -v python3 >/dev/null; then say "  ✗ python3 est introuvable : installe Python 3.10 ou plus récent."; exit 1; fi
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
  say "  ✗ Python $(python3 -c 'import platform; print(platform.python_version())') : il faut la version 3.10 ou plus récente."; exit 1
fi
ok "Python $(python3 -c 'import platform; print(platform.python_version())')"

if [ "$(uname -s)" = Darwin ]; then
  mkdir -p "${FILON_DATA:-$DIR/donnees}"
  say ""
  say "Sous macOS, pas de menu ni de fenêtre native : lance Filon avec"
  say "  python3 app/server.py        puis ouvre http://localhost:8787"
  say "ou ./app/launch.sh, qui démarre le serveur et ouvre ton navigateur."
  exit 0
fi

# Package names of the optional parts, by family of distributions (/etc/os-release)
FAMILY="$(
  # shellcheck disable=SC1091
  [ -r /etc/os-release ] && . /etc/os-release
  case " ${ID:-} ${ID_LIKE:-} " in
    *" debian "*|*" ubuntu "*) echo debian ;;
    *" fedora "*|*" rhel "*) echo fedora ;;
    *" arch "*) echo arch ;;
  esac
)"
case "$FAMILY" in
  debian) PKG_NATIVE="python3-gi gir1.2-adw-1 gir1.2-webkit-6.0"; PKG_PDF="poppler-utils"; PKG_NOTIFY="libnotify-bin"; INSTALL="sudo apt install" ;;
  fedora) PKG_NATIVE="python3-gobject libadwaita webkitgtk6.0"; PKG_PDF="poppler-utils"; PKG_NOTIFY="libnotify"; INSTALL="sudo dnf install" ;;
  arch) PKG_NATIVE="python-gobject libadwaita webkitgtk-6.0"; PKG_PDF="poppler"; PKG_NOTIFY="libnotify"; INSTALL="sudo pacman -S" ;;
  *) PKG_NATIVE="PyGObject, libadwaita et WebKitGTK 6"; PKG_PDF="poppler"; PKG_NOTIFY="libnotify"; INSTALL="" ;;
esac
pkg() { if [ -n "$INSTALL" ]; then printf '%s %s' "$INSTALL" "$1"; else printf '%s' "$1"; fi; }

NATIVE=0
if python3 -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); gi.require_version("WebKit", "6.0"); from gi.repository import Adw, Gtk, WebKit' 2>/dev/null; then
  NATIVE=1; ok "fenêtre native disponible (GTK 4, libadwaita, WebKitGTK 6)"
else
  warn "pas de fenêtre native : Filon s'ouvrira dans le navigateur. Pour l'avoir : $(pkg "$PKG_NATIVE")"
fi
if command -v pdftotext >/dev/null; then ok "pdftotext : le texte d'un CV en PDF sera lu"
else warn "pdftotext absent ($(pkg "$PKG_PDF")) : pour un CV en PDF, il faudra coller son texte"; fi
if command -v notify-send >/dev/null; then ok "notify-send : notifications de bureau"
else warn "notify-send absent ($(pkg "$PKG_NOTIFY")) : pas de notifications"; fi
if grep -qi microsoft /proc/version 2>/dev/null && ! command -v wslview >/dev/null; then
  warn "WSL : pour ouvrir le navigateur de Windows, installe wslu (commande wslview)"
fi

DATA="${FILON_DATA:-$DIR/donnees}"
mkdir -p "$DATA"
ok "dossier de données : $DATA (jamais envoyé dans git)"

# Exec of a .desktop file: each argument in double quotes (the folder may hold spaces), " ` $ \ escaped with
# a backslash, which the file format then doubles (a backslash becomes four), % doubled (the spec keeps it
# for field codes), and the data folder passed on when it is not the default one
q() { printf '"%s"' "$(printf '%s' "$1" | sed -e 's/\\/\\\\\\\\/g' -e 's/["`$]/\\\\&/g' -e 's/%/%%/g')"; }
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
if command -v update-desktop-database >/dev/null; then update-desktop-database "$APPS" >/dev/null 2>&1 || true; fi
ok "Filon est dans le menu des applications (clic droit : « Ouvrir dans le navigateur »)"

say ""
say "Pour commencer : lance Filon depuis le menu (ou : $EXEC)."
say "Au premier lancement, Filon te demande ton CV et ce que tu cherches."
say "Pour que des offres arrivent toutes seules, installe la veille : voir veille/LISEZMOI.md."
say "Pour tout retirer : ./desinstaller.sh (tes données restent)."
