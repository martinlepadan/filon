#!/usr/bin/env python3
"""Relit les documents écrits par la veille (brouillons, kits, préparations d'entretien), sans IA.

Signale ce qu'il faut vérifier avant de s'en servir :
  outils      un outil nommé dans un brouillon ou un kit qui n'apparaît ni dans le CV, ni dans le profil,
              ni parmi les compétences marquées « acquis » : le texte ne doit pas te l'attribuer ;
  chiffres    un chiffre qui n'apparaît dans aucune source (CV, profil, réglages, annonce, fiche, journal) :
              un résultat inventé ressemble à ça ;
  a_completer les passages entre crochets que la veille a laissés à compléter.
Un signalement n'est pas une erreur certaine : c'est un endroit à relire.

  python3 app/controle.py                      les documents qui ont quelque chose à relire
  python3 app/controle.py --depuis 2026-12-10  seulement ceux écrits depuis cette date (AAAA-MM-JJ)
  python3 app/controle.py --json
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

KINDS = ("brouillon", "kit", "entretien")
MONTHS = r"janvier|février|fevrier|mars|avril|mai|juin|juillet|août|aout|septembre|octobre|novembre|décembre|decembre"
_DATES = re.compile(
    rf"\b\d{{4}}-\d{{2}}(?:-\d{{2}})?\b|\b\d{{1,2}}(?:er)? (?:{MONTHS})(?: \d{{4}})?\b|\b\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?\b"
    r"|\b\d{1,2} ?h ?\d{0,2}\b|\b(?:19|20)\d{2}\b", re.I)
_NUM = re.compile(r"(?<![\w.,])(\d{1,3}(?:[   ]\d{3})+|\d+(?:[.,]\d+)?)(?:\s*(%|k€|€|k\b|x\b|M\b|Md\b))?")
_SPACES = re.compile(r"[   ]")
_PLACEHOLDER = re.compile(r"\[([^\]\n]{2,120})\](?!\()")
_LINK = re.compile(r"\]\([^)]*\)|https?://\S+")


def _norm(n: str) -> str:
    n = _SPACES.sub("", n).replace(",", ".")
    return n[:-2] if n.endswith(".0") else n


def all_numbers(text: str) -> set[str]:
    """Every figure of a source, dates included: « 1 400 » and « 1400 » are the same."""
    return {_norm(m[1]) for m in _NUM.finditer(text or "")}


def claimed_numbers(text: str) -> list[tuple[str, str]]:
    """The figures a document puts forward: with a unit, decimal, or 10 and more. Dates, years, hours,
    links and placeholders are left out, and so are small counts (« 3 phrases », « 2 minutes »).
    -> [(as written, normalized value)]"""
    text = _PLACEHOLDER.sub(" ", _LINK.sub(" ", text or ""))
    text = _DATES.sub(" ", text)
    out = []
    for m in _NUM.finditer(text):
        raw, unit = m[1], m[2]
        value = _norm(raw)
        try:
            big = float(value) >= 10
        except ValueError:
            continue
        if unit or "." in value or big:
            shown = f"{raw.strip()}{(' ' + unit) if unit and unit != 'x' else (unit or '')}"
            if all(shown != s for s, _ in out):
                out.append((shown, value))
    return out


def check(text: str, kind: str, sources: str, tools_known: set[str], canon: list) -> dict:
    """What to reread in one document. sources: everything the document may rightly draw from."""
    import cv
    known = all_numbers(sources)
    chiffres = [shown for shown, value in claimed_numbers(text) if value not in known]
    outils = []
    if kind in ("brouillon", "kit"):     # a preparation names tools to revise: that is its job
        outils = list(dict.fromkeys(word for name, word in cv.skills_found(_LINK.sub(" ", text), canon) if name not in tools_known))
    a_completer = list(dict.fromkeys(m[1].strip() for m in _PLACEHOLDER.finditer(text)))
    return {"outils": outils, "chiffres": chiffres, "a_completer": a_completer}


def count(result: dict) -> int:
    return sum(len(v) for v in result.values())


def documents(since: str | None = None) -> list[tuple[str, str, Path]]:
    """(kind, id, path) of the documents on disk, written since `since` (AAAA-MM-JJ) if given."""
    from chemins import DOC_DIRS, DRAFTS
    out = []
    for kind, folder in (("brouillon", DRAFTS), ("kit", DOC_DIRS["kit"]), ("entretien", DOC_DIRS["entretien"])):
        for p in sorted(folder.glob("*.md")) if folder.exists() else []:
            if since and datetime.fromtimestamp(p.stat().st_mtime).date().isoformat() < since:
                continue
            out.append((kind, p.stem, p))
    return out


def parse_since(argv: list[str]) -> str | None:
    """The date after --depuis, checked: « 18/12/2026 » would compare as text and reread everything."""
    if "--depuis" not in argv:
        return None
    i = argv.index("--depuis") + 1
    value = argv[i] if i < len(argv) else ""
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise SystemExit(f"--depuis : date attendue au format AAAA-MM-JJ (reçu « {value} »)") from None


def main(argv: list[str]) -> int:
    import server
    since = parse_since(argv)
    report = []
    for kind, item_id, path in documents(since):
        res = server.check_document(path.read_text(encoding="utf-8"), kind, item_id)
        if count(res):
            report.append({"type": kind, "id": item_id, "fichier": str(path), **res})
    if "--json" in argv:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    if not report:
        print("Rien à relire : aucun outil, aucun chiffre hors des sources, aucun passage à compléter.")
        return 0
    for r in report:
        print(f"{r['type']} {r['id']} ({r['fichier']})")
        if r["outils"]:
            print(f"  outils absents du CV et du profil : {', '.join(r['outils'])}")
        if r["chiffres"]:
            print(f"  chiffres introuvables dans les sources : {', '.join(r['chiffres'])}")
        if r["a_completer"]:
            print(f"  à compléter : {' ; '.join(r['a_completer'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
