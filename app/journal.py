#!/usr/bin/env python3
"""The veille notes when it runs, so the app can say « la veille de lundi n'est pas passée ».

Called by the veille prompts (veille/*.md), at the start and at the end of each run:

  python3 app/journal.py debut complete
  python3 app/journal.py fin complete --nouvelles 3
  python3 app/journal.py fin express --erreur "welcometothejungle ne répond pas" --nouvelles 0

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


def start(task: str) -> dict:
    data = load_json(JOURNAL, {"passages": []})
    run = {"tache": task, "debut": now(), "fin": None, "statut": "en cours", "nouvelles": None, "erreurs": []}
    data["passages"] = (data.get("passages") or [])[-(KEEP - 1):] + [run]
    DATA.mkdir(parents=True, exist_ok=True)
    write_json(JOURNAL, data)
    return run


def finish(task: str, new: int | None, errors: list[str]) -> dict:
    data = load_json(JOURNAL, {"passages": []})
    runs = data.get("passages") or []
    run = next((r for r in reversed(runs) if r.get("tache") == task and not r.get("fin")), None)
    if run is None:              # no « debut » written: still record the end
        run = {"tache": task, "debut": None}
        runs.append(run)
    run.update({"fin": now(), "statut": "erreur" if errors else "ok", "nouvelles": new, "erreurs": errors})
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
    new, errors, i = None, [], 2
    while i < len(argv):
        if argv[i] == "--nouvelles" and i + 1 < len(argv):
            new = int(argv[i + 1]) if argv[i + 1].isdigit() else None
            i += 2
        elif argv[i] == "--erreur" and i + 1 < len(argv):
            errors.append(" ".join(argv[i + 1].split())[:300])
            i += 2
        else:
            i += 1
    run = finish(task, new, errors)
    print(f"Passage « {task} » terminé : {run['statut']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
