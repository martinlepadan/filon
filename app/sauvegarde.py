#!/usr/bin/env python3
"""Daily copies of the data folder, so a bad write (from the app or the veille) never loses a decision.

The server makes one before the first change of each day, and at startup. Kept: the last 14 days,
plus the first copy of each of the last 6 months. A file unchanged since the previous copy is not
copied again but hard-linked to it (no extra space). The uploaded CV is not copied (only its text),
and pieces/ only stays in the copies of the last 14 days: a document removed from pieces/ is gone
from the copies two weeks later.

  python3 app/sauvegarde.py                  list the copies
  python3 app/sauvegarde.py --maintenant     make a copy now
  python3 app/sauvegarde.py --restaurer 2026-12-12 [--strict]
                                             put that day's files back (the current ones are copied first).
                                             Files that did not exist in that copy are kept and listed;
                                             --strict removes them (the uploaded CV and pieces/ are never removed).
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chemins import CV_DIR, DATA, PIECES, SAUVEGARDES  # noqa: E402

KEEP_DAYS = 14
KEEP_MONTHS = 6
KEEP_PIECES_DAYS = 14                # pieces/ is removed from older copies
SKIP = {"sauvegardes"}
KEEP_TIMED = 5                       # copies made by hand or before a restore (AAAA-MM-JJ-HHMMSS)
KEEP_FILES = 10                      # one-off copies of one file (profil-AAAA-MM-JJ-HHMMSS.md), per file
RETRY_SECONDS = 600                  # after a failed copy, try again 10 minutes later
_done: str | None = None             # the day a copy was made (or found) for, in this process
_failed_at: float | None = None       # time.monotonic() of the last failed copy (counted from boot: never 0 as « never »)
ERREUR: dict | None = None           # the last failure, shown by the app until a copy succeeds
_TIMED_FILE = re.compile(r"^(?P<stem>.+)-\d{4}-\d{2}-\d{2}-\d{6}(?P<ext>\.[^.]*)?$")


def _same(a: os.stat_result, b: os.stat_result) -> bool:
    return a.st_size == b.st_size and a.st_mtime_ns == b.st_mtime_ns


def _copy_file(src: Path, dest: Path, prev: Path | None) -> None:
    """Hard link to the previous copy's file when src has not changed since (like rsync --link-dest).
    The data files are replaced, never rewritten in place, so a linked copy cannot change later."""
    if prev is not None:
        try:
            if _same(src.stat(), prev.stat()):
                os.link(prev, dest)
                return
        except OSError:
            pass
    shutil.copy2(src, dest)


def _copy_tree(src: Path, dest: Path, prev: Path | None) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for p in src.iterdir():
        if p.name.startswith(".tmp-"):
            continue
        if p.is_dir() and not p.is_symlink():
            _copy_tree(p, dest / p.name, prev / p.name if prev else None)
        elif p.is_file():
            _copy_file(p, dest / p.name, prev / p.name if prev else None)


def _copy_into(dest: Path, cv_original: bool = False) -> None:
    tmp = dest.with_name(dest.name + ".partielle")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    before = [c for c in copies() if c != dest]
    prev = before[-1] if before else None
    for p in DATA.iterdir():
        if p.name in SKIP or p.name.startswith("."):
            continue
        if p.name == "cv" and p.is_dir() and not cv_original:
            # the uploaded file does not change: only its text, which can be edited
            if (p / "cv.txt").is_file():
                (tmp / "cv").mkdir()
                _copy_file(p / "cv.txt", tmp / "cv" / "cv.txt", prev / "cv" / "cv.txt" if prev else None)
        elif p.is_dir():
            _copy_tree(p, tmp / p.name, prev / p.name if prev else None)
        elif p.is_file():
            _copy_file(p, tmp / p.name, prev / p.name if prev else None)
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
    old = (date.today() - timedelta(days=KEEP_PIECES_DAYS)).isoformat()
    for p in all_copies:
        if p in keep and p.name[:10] < old:
            shutil.rmtree(p / PIECES.name, ignore_errors=True)
    files: dict[str, list[Path]] = {}
    for p in SAUVEGARDES.iterdir() if SAUVEGARDES.exists() else []:
        m = _TIMED_FILE.match(p.name)
        if m and p.is_file():
            files.setdefault(m["stem"] + (m["ext"] or ""), []).append(p)
    for group in files.values():
        for p in sorted(group)[:-KEEP_FILES]:
            p.unlink(missing_ok=True)


def daily() -> Path | None:
    """One copy per day; cheap to call before every write. A failed copy is tried again 10 minutes
    later, and stays in ERREUR (shown by the app) until one succeeds."""
    global _done, _failed_at, ERREUR
    today = date.today().isoformat()
    if _done == today or not DATA.exists() or (_failed_at is not None and time.monotonic() - _failed_at < RETRY_SECONDS):
        return None
    dest = SAUVEGARDES / today
    if dest.exists():
        _done, ERREUR = today, None
        return None
    try:
        SAUVEGARDES.mkdir(parents=True, exist_ok=True)
        _copy_into(dest)
        prune()
    except OSError as e:             # a full disk must not stop the app from saving
        _failed_at = time.monotonic()
        ERREUR = {"fichier": "sauvegardes", "code": "sauvegarde", "grave": False,
                  "message": f"La copie de sécurité du jour a échoué ({e.strerror or e}). "
                             "Filon réessaiera dans 10 minutes ; vérifie la place libre sur le disque."}
        print(f"Sauvegarde impossible : {e}", file=sys.stderr)
        return None
    _done, _failed_at, ERREUR = today, None, None
    return dest


def keep_copy(path: Path) -> Path:
    """A one-off copy of one file before it is replaced (the profile rewritten from the settings).
    The last 10 of each file are kept."""
    SAUVEGARDES.mkdir(parents=True, exist_ok=True)
    dest = SAUVEGARDES / f"{path.stem}-{datetime.now():%Y-%m-%d-%H%M%S}{path.suffix}"
    shutil.copy2(path, dest)
    prune()
    return dest


def now(cv_original: bool = False) -> Path:
    dest = SAUVEGARDES / datetime.now().strftime("%Y-%m-%d-%H%M%S")
    n = 1
    while dest.exists():              # two copies within one second (a restore right after a copy)
        n += 1
        dest = SAUVEGARDES / f"{datetime.now():%Y-%m-%d-%H%M%S}-{n}"
    SAUVEGARDES.mkdir(parents=True, exist_ok=True)
    _copy_into(dest, cv_original)
    prune()
    return dest


def _files(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and not p.name.startswith(".")}


def _protected(rel: str, src: Path) -> bool:
    """Never removed by a restore: the uploaded CV, and pieces/ when the copy has none (older than 14 days)."""
    parts = Path(rel).parts
    return (parts[0] == CV_DIR.name and rel != f"{CV_DIR.name}/cv.txt") or (parts[0] == PIECES.name and not (src / PIECES.name).is_dir()) \
        or parts[0] in SKIP or parts[0].startswith(".")


def restore(name: str, strict: bool = False) -> Path:
    """Put a copy back -> the copy of the state before. See restore_details."""
    return restore_details(name, strict)[0]


def restore_details(name: str, strict: bool = False) -> tuple[Path, list[str]]:
    """Put a copy back, file by file -> (the copy of the state before, files of now that the copy lacks).
    Those files are kept unless strict (then removed: they remain in the copy « before »)."""
    from verrou import verrou
    src = SAUVEGARDES / name
    if not src.is_dir() or src not in copies():
        raise SystemExit(f"Pas de copie « {name} ». Copies disponibles : {', '.join(p.name for p in copies()) or 'aucune'}")
    with verrou():                    # neither the app nor the veille writes meanwhile
        before = now(cv_original=True)
        wanted = _files(src)
        extra = sorted(rel for rel in _files(DATA) - wanted if not _protected(rel, src))
        for rel in sorted(wanted):
            target = DATA / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(f".tmp-restaure-{target.name}")
            shutil.copy2(src / rel, tmp)
            os.replace(tmp, target)    # a new file: never rewrites the copy's hard links in place
        if strict:
            for rel in extra:
                (DATA / rel).unlink(missing_ok=True)
    return before, extra


def main(argv: list[str]) -> int:
    if "--maintenant" in argv:
        print(f"Copie faite : {now()}")
    elif "--restaurer" in argv:
        i = argv.index("--restaurer")
        if i + 1 >= len(argv):
            raise SystemExit("Indique la copie : --restaurer AAAA-MM-JJ")
        before, extra = restore_details(argv[i + 1], strict="--strict" in argv)
        print(f"Restauré depuis {argv[i + 1]}. L'état d'avant est gardé dans {before}. Relance Filon.")
        if extra:
            print(("Retirés (ils sont dans la copie d'avant) : " if "--strict" in argv
                   else "Absents de la copie, laissés en place (--strict pour les retirer) : ") + ", ".join(extra))
    else:
        found = copies()
        print(f"Données : {DATA}")
        print("\n".join(f"  {p.name}" for p in found) if found else "Aucune copie pour l'instant.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
