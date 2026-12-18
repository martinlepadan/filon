#!/usr/bin/env python3
"""The veille notes when it runs, so the app can say « la veille de lundi n'est pas passée ».

Called by the veille prompts (veille/*.md), at the start and at the end of each run:

  python3 app/journal.py debut complete
  python3 app/journal.py fin complete --nouvelles 3
  python3 app/journal.py fin express --nouvelles 0 --erreur "recherche web indisponible" --remarque "Sonos : 404"

--erreur   a failure of the run itself: a script that fails, a step not done, web search down.
           The run is « erreur » and the app shows a banner.
--remarque what is worth knowing but is not a failure: a dead or unreadable career page, a site that
           limits requests (429), an offer that cannot be checked. The run stays « ok ».
Both are kept in « erreurs » (the app lists them as the remarks of the run); « remarques » holds
the remarks alone.

« debut » also makes the daily copy of the data folder (app/sauvegarde.py), if the app has not made it today.
A run with a « debut » and no « fin » stopped halfway: the app shows it as interrupted.
The last 60 runs are kept in journal_veille.json.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from affinite import load_json, write_json  # noqa: E402
from chemins import DATA, JOURNAL  # noqa: E402

KEEP = 60


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def backup() -> None:
    """The copy of the day, before the veille writes anything (the server only makes it when it runs)."""
    try:
        import sauvegarde
        sauvegarde.daily()
    except OSError as e:          # a full disk must not stop the run: the veille notes it
        print(f"Copie de sauvegarde impossible : {e}")


def start(task: str) -> dict:
    backup()
    data = load_json(JOURNAL, {"passages": []})
    run = {"tache": task, "debut": now(), "fin": None, "statut": "en cours", "nouvelles": None, "erreurs": []}
    data["passages"] = (data.get("passages") or [])[-(KEEP - 1):] + [run]
    DATA.mkdir(parents=True, exist_ok=True)
    write_json(JOURNAL, data)
    return run


def finish(task: str, new: int | None, errors: list[str], remarks: list[str] | None = None) -> dict:
    remarks = remarks or []
    data = load_json(JOURNAL, {"passages": []})
    runs = data.get("passages") or []
    run = next((r for r in reversed(runs) if r.get("tache") == task and not r.get("fin")), None)
    if run is None:              # no « debut » written: still record the end
        run = {"tache": task, "debut": None}
        runs.append(run)
    run.update({"fin": now(), "statut": "erreur" if errors else "ok", "nouvelles": new,
                "erreurs": [*errors, *remarks], "remarques": remarks})
    data["passages"] = runs[-KEEP:]
    write_json(JOURNAL, data)
    return run


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("debut", "fin"):
        print(__doc__)
        return 2
    task = argv[1]
    if argv[0] == "debut":
        start(task)
        print(f"Passage « {task} » commencé.")
        return 0
    new, errors, remarks, i = None, [], [], 2
    while i < len(argv):
        if argv[i] == "--nouvelles" and i + 1 < len(argv):
            new = int(argv[i + 1]) if argv[i + 1].isdigit() else None
            i += 2
        elif argv[i] in ("--erreur", "--remarque") and i + 1 < len(argv):
            (errors if argv[i] == "--erreur" else remarks).append(" ".join(argv[i + 1].split())[:300])
            i += 2
        else:
            i += 1
    run = finish(task, new, errors, remarks)
    label = "ok avec remarques" if run["statut"] == "ok" and remarks else run["statut"]
    print(f"Passage « {task} » terminé : {label}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
