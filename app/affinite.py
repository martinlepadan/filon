#!/usr/bin/env python3
"""Affinité apprise à partir du tri façon Tinder.

Fichiers (dans le dossier de données, voir chemins.py) :
  gouts.json        les swipes : {"exploration": 0.25, "swipes": {"o-12": {"choice": "oui", "reasons": [...], ...}}}
  etiquettes.json   les étiquettes de chaque offre (domaine, structure, nature, secteur)

Principe, volontairement simple et lisible :
  - un swipe donne un poids : non = -1, oui = +1, coup de cœur = +2 ;
  - les raisons disent quelle dimension est visée (« sujet » -> domaine, etc.).
    Un « non » pour une raison pratique (durée, dates, paie, lieu, niveau, éthique) n'apprend
    presque rien sur les goûts : on ne veut pas fuir un domaine à cause d'une durée ;
  - le score d'une étiquette est tiré vers zéro tant qu'il y a peu de swipes (prior),
    pour ne pas conclure trop vite et garder de la place à l'exploration ;
  - l'affinité d'une offre est la moyenne de ses dimensions, ramenée entre 0 et 100 %.
  - Elle ne filtre rien : c'est un signal affiché à côté de la note du barème.

En ligne de commande (pour la veille) :
  python3 app/affinite.py            -> résumé lisible des goûts appris
  python3 app/affinite.py --json     -> affinités de toutes les offres étiquetées, en JSON
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chemins import ETIQUETTES, GOUTS  # noqa: E402

DIMS = ("domaine", "structure", "nature", "secteur")
CHOICE_WEIGHT = {"non": -1.0, "oui": 1.0, "coeur": 2.0}
# raison cochée -> dimension visée
REASON_DIM = {"sujet": "domaine", "structure": "structure", "nature": "nature", "secteur": "secteur"}
PRACTICAL = {"duree", "dates", "paie", "lieu", "niveau", "ethique"}
REASONS = set(REASON_DIM) | PRACTICAL          # every reason a swipe may carry
CHOICES = set(CHOICE_WEIGHT)
PRIOR = 2.0            # swipes « fantômes » neutres par étiquette
MIN_EVIDENCE = 1.5     # en dessous, l'affinité d'une offre est « inconnue »
DEFAULT_EXPLORATION = 0.25


class FichierIllisible(Exception):
    """A data file exists but cannot be read: it is never overwritten until it is fixed or removed."""

    def __init__(self, probleme: dict):
        super().__init__(probleme["message"])
        self.probleme = probleme


# path -> problem, for the data files found unreadable at their last reading (shown by the app)
ILLISIBLES: dict[str, dict] = {}


def _set_aside(path: Path, raw: bytes) -> str:
    """A copy of the unreadable file next to it (once per content): <name>.illisible-AAAAMMJJ-HHMMSS."""
    for old in sorted(path.parent.glob(path.name + ".illisible-*")):
        try:
            if old.read_bytes() == raw:
                return old.name
        except OSError:
            continue
    dest = path.with_name(f"{path.name}.illisible-{datetime.now():%Y%m%d-%H%M%S}")
    try:
        dest.write_bytes(raw)
    except OSError:
        return ""
    return dest.name


def _unreadable(path: Path, why: str, raw: bytes | None) -> dict:
    copy = _set_aside(path, raw) if raw is not None else ""
    p = {"fichier": path.name, "code": "illisible", "grave": True,
         "message": f"{path.name} est illisible ({why}). Filon ne l'écrase pas : "
                    + (f"une copie est gardée dans {copy}. " if copy else "")
                    + "Corrige-le (ou supprime-le pour repartir de zéro), puis recharge la page.",
         "copie": copy or None}
    ILLISIBLES[str(path)] = p
    return p


def load_json(path: Path, default, check=None):
    """The file's content; default if it does not exist. If it exists but is unreadable (bad JSON, bad
    encoding, a root of another type than default, or check(data) returns a reason), it is copied aside,
    noted in ILLISIBLES (write_json then refuses it) and default is returned."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        ILLISIBLES.pop(str(path), None)
        return default
    except OSError as e:
        _unreadable(path, f"lecture impossible : {e.strerror or e}", None)
        return default
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except UnicodeDecodeError:
        _unreadable(path, "encodage autre que UTF-8", raw)
        return default
    except json.JSONDecodeError as e:
        _unreadable(path, f"JSON invalide ligne {e.lineno}, colonne {e.colno}", raw)
        return default
    why = None
    if default is not None and not isinstance(data, type(default)):
        why = f"{'un objet' if isinstance(default, dict) else 'une liste'} est attendu"
    elif check:
        why = check(data)
    if why:
        _unreadable(path, why, raw)
        return default
    ILLISIBLES.pop(str(path), None)
    return data


def writable(path: Path) -> None:
    """Raise FichierIllisible if path was found unreadable at its last reading."""
    p = ILLISIBLES.get(str(path))
    if p:
        raise FichierIllisible(p)


def write_json(path: Path, data) -> None:
    """Atomic write: a crash never leaves a half-written file behind. Refused on an unreadable file."""
    writable(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def write_text_atomic(path: Path, text: str | bytes) -> None:
    """Same for a text (or binary) file: profil.md, drafts, cv.txt, ads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=path.suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text if isinstance(text, bytes) else text.encode("utf-8"))
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def _gouts_problem(data: dict) -> str | None:
    if not isinstance(data.get("swipes", {}), dict):
        return "« swipes » n'est pas un objet"
    if any(not isinstance(v, dict) for v in data.get("swipes", {}).values()):
        return "un swipe n'est pas un objet"
    return None


def load_gouts() -> dict:
    data = load_json(GOUTS, {}, _gouts_problem)
    data.setdefault("exploration", DEFAULT_EXPLORATION)
    data.setdefault("swipes", {})
    return data


def save_gouts(data: dict) -> None:
    write_json(GOUTS, data)


def load_tags() -> dict:
    data = load_json(ETIQUETTES, {}, lambda d: None if isinstance(d.get("offres", {}), dict) else "« offres » n'est pas un objet")
    return {k: v for k, v in data.get("offres", {}).items() if isinstance(v, dict)}


def tag_values(tags: dict, dim: str) -> list[str]:
    v = tags.get(dim)
    if not v:
        return []
    return [x for x in (v if isinstance(v, list) else [v]) if x]


def dim_factor(dim: str, choice: str, reasons: list[str]) -> float:
    targeted = {REASON_DIM[r] for r in reasons if r in REASON_DIM}
    if targeted:
        return 1.0 if dim in targeted else 0.0
    if choice == "non" and any(r in PRACTICAL for r in reasons):
        return 0.15
    return 0.5


def tag_scores(gouts: dict, tags: dict) -> dict:
    """{(dim, value): {"sum": float, "n": float, "score": float}}"""
    acc: dict = {}
    for oid, sw in gouts.get("swipes", {}).items():
        t = tags.get(oid)
        w = CHOICE_WEIGHT.get(sw.get("choice"))
        if not t or w is None or (sw["choice"] == "non" and sw.get("doublon")):
            continue      # a « non » to a duplicate says nothing about tastes
        reasons = sw.get("reasons") or []
        for dim in DIMS:
            f = dim_factor(dim, sw["choice"], reasons)
            if not f:
                continue
            for v in tag_values(t, dim):
                a = acc.setdefault((dim, v), {"sum": 0.0, "n": 0.0})
                a["sum"] += w * f
                a["n"] += f
    for a in acc.values():
        a["score"] = max(-1.0, min(1.0, a["sum"] / (a["n"] + PRIOR)))
    return acc


def offer_affinity(tags: dict, scores: dict) -> dict:
    parts, evidence = [], 0.0
    for dim in DIMS:
        vals = [scores.get((dim, v)) for v in tag_values(tags, dim)]
        vals = [s for s in vals if s]
        if vals:
            parts.append(sum(s["score"] for s in vals) / len(vals))
            evidence += max(s["n"] for s in vals)
        else:
            parts.append(0.0)
    x = sum(parts) / len(DIMS)
    known = evidence >= MIN_EVIDENCE
    return {"percent": round(50 + 50 * x) if known else None, "evidence": round(evidence, 2), "known": known}


def compute(gouts: dict | None = None, tags: dict | None = None) -> dict:
    gouts = load_gouts() if gouts is None else gouts
    tags = load_tags() if tags is None else tags
    scores = tag_scores(gouts, tags)
    return {
        "exploration": gouts["exploration"],
        "nSwipes": len(gouts["swipes"]),
        "offers": {oid: offer_affinity(t, scores) for oid, t in tags.items()},
        "tags": sorted(
            ({"dim": d, "value": v, "score": round(s["score"], 3), "n": round(s["n"], 2)} for (d, v), s in scores.items()),
            key=lambda r: -r["score"],
        ),
    }


REASON_LABEL = {
    "sujet": "sujet", "structure": "structure", "nature": "type de poste", "secteur": "secteur",
    "duree": "durée", "dates": "dates", "paie": "paie", "lieu": "lieu", "niveau": "niveau demandé", "ethique": "éthique",
}


def refusals(gouts: dict) -> list[str]:
    """Why offers were turned down: counted reasons, then the free notes."""
    counts: dict = {}
    notes = []
    for oid, sw in gouts.get("swipes", {}).items():
        if sw.get("choice") != "non":
            continue
        for r in sw.get("reasons") or []:
            counts[r] = counts.get(r, 0) + 1
        if sw.get("note"):
            notes.append(f"{oid} : « {sw['note']} »")
    lines = []
    if counts:
        lines.append("Motifs de refus : " + ", ".join(f"{REASON_LABEL.get(r, r)} ×{n}" for r, n in sorted(counts.items(), key=lambda x: -x[1])))
    if notes:
        lines.append("Précisions écrites au refus : " + " ; ".join(notes[-12:]))
    return lines


def summary(res: dict, gouts: dict) -> str:
    lines = [f"Goûts appris : {res['nSwipes']} offres triées, dont {round(res['exploration'] * 100)} % montrées hors des habitudes."]
    lines += refusals(gouts)
    if not res["tags"]:
        return "\n".join(lines) + "\nPas encore assez d'offres triées : toutes les affinités sont inconnues."
    sure = [t for t in res["tags"] if t["n"] >= 1]
    lines.append("Aimé : " + (", ".join(f"{t['value']} ({t['dim']}, {t['score']:+.2f})" for t in sure if t["score"] > 0.15)[:600] or "rien de net"))
    lines.append("Moins aimé : " + (", ".join(f"{t['value']} ({t['dim']}, {t['score']:+.2f})" for t in reversed(sure) if t["score"] < -0.15)[:600] or "rien de net"))
    return "\n".join(lines)


if __name__ == "__main__":
    gouts = load_gouts()
    out = compute(gouts)
    if "--json" in sys.argv:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print(summary(out, gouts))
