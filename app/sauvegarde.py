#!/usr/bin/env python3
"""Daily copies of the data folder, so a bad write (from the app or the veille) never loses a decision.

The server makes one before the first change of each day, and at startup. Kept: the last 14 days,
plus the first copy of each of the last 6 months. The CV file and older copies are not copied again.

  python3 app/sauvegarde.py                  list the copies
  python3 app/sauvegarde.py --maintenant     make a copy now
  python3 app/sauvegarde.py --restaurer 2026-12-12
                                             put that day's files back (the current ones are copied first)
"""

from __future__ import annotations

import shutil
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chemins import DATA, SAUVEGARDES  # noqa: E402

KEEP_DAYS = 14
KEEP_MONTHS = 6
SKIP = {"sauvegardes"}
KEEP_TIMED = 5                       # copies made by hand or before a restore (AAAA-MM-JJ-HHMMSS)
_done: str | None = None             # the day a copy was last checked for, in this process


def _copy_into(dest: Path) -> None:
    tmp = dest.with_name(dest.name + ".partielle")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for p in DATA.iterdir():
        if p.name in SKIP or p.name.startswith("."):
            continue
        if p.name == "cv":            # the uploaded file does not change: only its text, which can be edited
            if (p / "cv.txt").is_file():
                (tmp / "cv").mkdir()
                shutil.copy2(p / "cv.txt", tmp / "cv" / "cv.txt")
        elif p.is_dir():
            shutil.copytree(p, tmp / p.name, ignore=shutil.ignore_patterns(".tmp-*"))
        elif p.is_file():
            shutil.copy2(p, tmp / p.name)
    tmp.rename(dest)                 # a copy is never half there


def copies() -> list[Path]:
    if not SAUVEGARDES.exists():
        return []
    return sorted(p for p in SAUVEGARDES.iterdir() if p.is_dir() and len(p.name) >= 10 and p.name[:4].isdigit()
                  and not p.name.endswith(".partielle"))


def prune() -> None:
    all_copies = copies()
    days = [p for p in all_copies if len(p.name) == 10]          # one a day, made by daily()
    timed = [p for p in all_copies if len(p.name) > 10]
    keep = set(days[-KEEP_DAYS:]) | set(timed[-KEEP_TIMED:])
    months: dict[str, Path] = {}
    for p in days:
        months.setdefault(p.name[:7], p)
    keep |= set(sorted(months.values())[-KEEP_MONTHS:])
    for p in all_copies:
        if p not in keep:
            shutil.rmtree(p, ignore_errors=True)


def daily() -> Path | None:
    """One copy per day; cheap to call before every write."""
    global _done
    today = date.today().isoformat()
    if _done == today or not DATA.exists():
        return None
    _done = today
    dest = SAUVEGARDES / today
    if dest.exists():
        return None
    SAUVEGARDES.mkdir(parents=True, exist_ok=True)
    try:
        _copy_into(dest)
        prune()
    except OSError as e:             # a full disk must not stop the app from saving
        print(f"Sauvegarde impossible : {e}", file=sys.stderr)
        return None
    return dest


def keep_copy(path: Path) -> Path:
    """A one-off copy of one file before it is replaced (the profile rewritten from the settings)."""
    SAUVEGARDES.mkdir(parents=True, exist_ok=True)
    dest = SAUVEGARDES / f"{path.stem}-{datetime.now():%Y-%m-%d-%H%M%S}{path.suffix}"
    shutil.copy2(path, dest)
    return dest


def now() -> Path:
    dest = SAUVEGARDES / datetime.now().strftime("%Y-%m-%d-%H%M%S")
    SAUVEGARDES.mkdir(parents=True, exist_ok=True)
    _copy_into(dest)
    prune()
    return dest


def restore(name: str) -> Path:
    src = SAUVEGARDES / name
    if not src.is_dir() or src not in copies():
        raise SystemExit(f"Pas de copie « {name} ». Copies disponibles : {', '.join(p.name for p in copies()) or 'aucune'}")
    before = now()
    for p in src.iterdir():
        target = DATA / p.name
        if p.is_dir():
            shutil.rmtree(target, ignore_errors=True)
            shutil.copytree(p, target)
        else:
            shutil.copy2(p, target)
    return before


def main(argv: list[str]) -> int:
    if "--maintenant" in argv:
        print(f"Copie faite : {now()}")
    elif "--restaurer" in argv:
        i = argv.index("--restaurer")
        if i + 1 >= len(argv):
            raise SystemExit("Indique la copie : --restaurer AAAA-MM-JJ")
        before = restore(argv[i + 1])
        print(f"Restauré depuis {argv[i + 1]}. L'état d'avant est gardé dans {before}. Relance Filon.")
    else:
        found = copies()
        print(f"Données : {DATA}")
        print("\n".join(f"  {p.name}" for p in found) if found else "Aucune copie pour l'instant.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
