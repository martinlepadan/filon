#!/usr/bin/env python3
"""Notifications de bureau pour ce qui ne doit pas attendre la prochaine ouverture de Filon.

Envoie une notification (notify-send) une seule fois pour :
  - une nouvelle offre notée 4 ou 5 (titre, paie, date limite) ;
  - une date limite dans 3 jours ou moins, pour une offre pas encore envoyée ;
  - une annonce suivie qui vient d'être retirée (d'après en_ligne.json) ;
  - un kit de candidature ou une préparation d'entretien prêts (kits/, entretiens/) ;
  - une offre repérée chez une entreprise suivie (entreprises.json, écrit par entreprises.py).

Ce qui a déjà été signalé est noté dans alertes.json. Au tout premier passage, l'existant
est marqué comme vu sans notifier, pour ne pas envoyer 30 notifications d'un coup.

  python3 app/alerte.py              envoie ce qui est nouveau, affiche ce qui a été envoyé
  python3 app/alerte.py --dry-run    affiche sans envoyer ni rien enregistrer
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402  (reuses the item model, read only)

from chemins import ALERTES, DOC_DIRS  # noqa: E402
SOON_DAYS = 3


def pending_alerts(items: list[dict], seen: dict, online: dict, found: dict | None = None) -> list[tuple[str, str, str, str]]:
    """[(key, urgency, title, body)] not yet in seen."""
    out = []
    today = date.today()
    for it in items:
        if it["kind"] != "offre" or it["status"] == "clos":
            continue
        org = it["org"].split("(")[0].split(",")[0].strip()
        pay = it["pay"] if it["pay"] != "inconnue" else "paie inconnue"
        if (it["score"] or 0) >= 4 and it["status"] == "nouveau":
            limit = f" · limite {it['deadline']}" if it["deadline"] else ""
            out.append((f"offre:{it['id']}", "critical" if it["score"] == 5 else "normal",
                        f"Filon · offre notée {it['score']}/5 : {org}", f"{it['title']}\n{pay}{limit}"))
        if it["deadline"] and it["status"] in ("nouveau", "a_faire"):
            days = (date.fromisoformat(it["deadline"]) - today).days
            if 0 <= days <= SOON_DAYS:
                when = "aujourd'hui" if days == 0 else "demain" if days == 1 else f"dans {days} jours"
                out.append((f"limite:{it['id']}:{it['deadline']}", "critical",
                            f"Filon · date limite {when} : {org}", it["title"]))
        state = online.get(it["id"], {})
        if state.get("etat") == "retiree":
            out.append((f"retiree:{it['id']}", "normal", f"Filon · annonce retirée : {org}",
                        f"{it['title']}\nÀ clore dans Filon ({state.get('detail', '')})."))
    for kind, folder, label in (("kit", "kits", "Kit de candidature prêt"), ("entretien", "entretiens", "Préparation d'entretien prête")):
        for p in sorted(DOC_DIRS[kind].glob("o-*.md")):
            it = next((i for i in items if i["id"] == p.stem), None)
            name = it["org"].split("(")[0].strip() if it else p.stem
            out.append((f"{folder}:{p.stem}:{int(p.stat().st_mtime)}", "normal", f"Filon · {label} : {name}",
                        it["title"] if it else ""))
    from entreprises import norm_url
    followed = {norm_url(it["url"]) for it in items if it.get("url")}
    for url, f in (found or {}).items():
        if f.get("etat") == "nouvelle" and norm_url(url) not in followed:   # already in offres.csv: nothing new
            out.append((f"entreprise:{url}", "normal", f"Filon · offre repérée chez {f.get('entreprise', '')}",
                        f"{f.get('titre', '')}\n{f.get('lieu') or 'lieu non indiqué'} · à regarder dans Veille, « Entreprises suivies »"))
    return [a for a in out if a[0] not in seen]


def notify(urgency: str, title: str, body: str, card: str | None = None) -> bool | None:
    """True if sent, False if notify-send failed (no session bus in a scheduled task, say: try again next
    time), None if notify-send is not installed (nothing to try again).

    With a card, the notification has an « Ouvrir » button: a small process waits for the click
    (notify-send --wait), then opens Filon on that card. It ends when the notification is closed."""
    if not shutil.which("notify-send"):
        return None
    if not card:
        try:
            return subprocess.run(notify_command(urgency, title, body), capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False
    try:   # the waiting process gets the words only, and builds its notify-send call itself
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--attendre", card, urgency, title, body],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    return True


def open_card(card: str) -> None:
    """Filon's window on that card, or the browser if the window cannot run here (no GTK)."""
    app = Path(__file__).resolve().parent
    try:
        import gi  # noqa: F401
        gi.require_version("WebKit", "6.0")
        subprocess.Popen([sys.executable, str(app / "fenetre.py"), "--fiche", card], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (ImportError, ValueError):
        subprocess.Popen([str(app / "launch.sh"), f"?fiche={card}"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


URGENCIES = ("low", "normal", "critical")


def notify_command(urgency: str, title: str, body: str, wait: bool = False) -> list[str]:
    """The notify-send call, always built here: nothing from the command line is ever run."""
    return ["notify-send", "-a", "Filon", "-u", urgency if urgency in URGENCIES else "normal", "-i", "mail-message-new",
            *(["--action=ouvrir=Ouvrir dans Filon", "--wait"] if wait else []), "--", title, body]


def wait_for_click(card: str, urgency: str, title: str, body: str) -> int:
    if not server.ID_RE.fullmatch(card):
        return 2
    r = subprocess.run(notify_command(urgency, title, body, wait=True), capture_output=True, text=True)
    if r.stdout.strip() == "ouvrir":
        open_card(card)
    return 0


def main() -> int:
    if len(sys.argv) == 6 and sys.argv[1] == "--attendre":
        return wait_for_click(*sys.argv[2:6])
    dry = "--dry-run" in sys.argv
    data = server.load_json(ALERTES, {}, server._dict_of("vus"))
    first_run = "vus" not in data
    seen = data.get("vus", {})
    items = server.items_now(server.reglages.load(), server.load_suivi())
    online = server.load_json(server.EN_LIGNE, {}, server._dict_of("offres")).get("offres", {})
    found = server.load_json(server.entreprises.ENTREPRISES, {}, server._dict_of("trouvees")).get("trouvees", {})
    todo = pending_alerts(items, seen, online, found)
    today = date.today().isoformat()
    sent = 0
    for key, urgency, title, body in todo:
        if first_run:
            seen[key] = today
            continue
        if dry:
            print(f"[à envoyer] {title} — {body.splitlines()[0] if body else ''}")
            continue
        card = key.split(":")[1] if key.split(":")[1].startswith("o-") else None
        result = notify(urgency, title, body, card)
        if result:
            sent += 1
            print(f"Envoyé : {title}")
        elif result is None:
            print(f"Non envoyé (notify-send n'est pas installé) : {title}")
        else:
            print(f"Non envoyé (notify-send a échoué, nouvel essai au prochain passage) : {title}")
            continue                  # not marked as seen: it is sent next time
        seen[key] = today
    if not dry:
        try:
            server.write_json(ALERTES, {"vus": seen})
        except server.FichierIllisible as e:
            print(f"Erreur : {e}", file=sys.stderr)
            return 1
    if first_run:
        print(f"Premier passage : {len(todo)} éléments existants marqués comme vus, aucune notification.")
    elif not todo:
        print("Rien de nouveau à signaler.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
