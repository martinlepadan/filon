"""La banque de questions d'entretien : ce qu'on t'a vraiment demandé, ce que les préparations prévoient,
les classiques, et les tiennes. Tout est relu à chaque fois depuis les fichiers : seul ton travail sur
chaque question (prête, à retravailler, ta réponse) est enregistré, dans suivi.json « banque ».

  suivi["banque"] = {"perso": [{"texte", "date"}],
                     "etats": {"<clé>": {"etat": "prete" | "revoir", "reponse": "...", "date": "AAAA-MM-JJ", "essais": 3}}}
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

CLASSIQUES = [
    "Présente-toi en deux minutes.",
    "Pourquoi ce poste, et pourquoi chez nous ?",
    "Parle-moi d'un projet qui te tient à cœur : ton rôle, ce que tu as fait, le résultat.",
    "Raconte une difficulté technique et comment tu l'as résolue.",
    "Un échec ou une erreur, et ce que tu en as tiré.",
    "Comment travailles-tu en équipe ? Un exemple concret.",
    "Quel est ton principal point à améliorer ?",
    "Où te vois-tu dans deux ou trois ans ?",
    "As-tu des questions pour nous ?",
]
ETATS = {"prete", "revoir"}
_HEAD = re.compile(r"^#{1,4}\s*(.+?)\s*$")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.+)$")
_MD = re.compile(r"\*\*|__|`|\*")


def key(text: str) -> str:
    """Same question written twice (case, accents, punctuation) -> same key."""
    t = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    t = "".join(c if c.isalnum() else " " for c in t)
    return hashlib.sha1(" ".join(t.split()).encode()).hexdigest()[:12]


def _clean(text: str) -> str:
    return " ".join(_MD.sub("", text).split()).strip()


def from_preparation(md: str) -> list[tuple[str, str]]:
    """[(question, aide)] of the « Questions techniques probables » section of a preparation."""
    out, inside = [], False
    for line in md.splitlines():
        h = _HEAD.match(line)
        if h:
            inside = bool(re.search(r"questions? (techniques?|probables?)", h[1], re.I))
            continue
        m = _ITEM.match(line) if inside else None
        if not m:
            continue
        text = _clean(m[1])
        q, mark, rest = text.partition("?")
        if mark:
            out.append((f"{q.strip()} ?", rest.strip(" :—–-.")))
        elif text:
            out.append((text, ""))
    return out


def from_journal(text: str) -> list[str]:
    """The questions noted after an interview: sentences ending with « ? », else one per line or « ; »."""
    text = (text or "").strip()
    asked = [s.strip(" -•\t") + " ?" for s in re.findall(r"[^?\n;]+?(?=\?)", text) if len(s.strip(" -•\t")) > 3]
    if asked:
        return asked
    return [s.strip(" -•\t") for s in re.split(r"[\n;]", text) if len(s.strip(" -•\t")) > 3]


def build(suivi: dict, items: list[dict], prep_dir: Path) -> list[dict]:
    """Every question with where it comes from and what was done with it, the ones to work on first."""
    by_key: dict[str, dict] = {}
    names = {i["id"]: i["org"].split("(")[0].split(",")[0].strip() for i in items}

    def add(text: str, source: dict, aide: str = "") -> None:
        text = text.strip()
        if not text:
            return
        k = key(text)
        q = by_key.setdefault(k, {"key": k, "texte": text, "aide": "", "sources": []})
        if aide and not q["aide"]:
            q["aide"] = aide
        if source not in q["sources"]:
            q["sources"].append(source)

    for item_id, entry in suivi.get("items", {}).items():
        for j in entry.get("journal", []) or []:
            for text in from_journal(j.get("questions", "")):
                add(text, {"type": "journal", "id": item_id, "org": names.get(item_id, item_id), "date": j.get("date")})
    if prep_dir.exists():
        for p in sorted(prep_dir.glob("*.md")):
            for text, aide in from_preparation(p.read_text(encoding="utf-8")):
                add(text, {"type": "preparation", "id": p.stem, "org": names.get(p.stem, p.stem)}, aide)
    bank = suivi.get("banque", {})
    for mine in bank.get("perso", []):
        add(mine.get("texte", ""), {"type": "perso"})
    for text in CLASSIQUES:
        add(text, {"type": "classique"})
    etats = bank.get("etats", {})
    out = []
    for q in by_key.values():
        e = etats.get(q["key"], {})
        out.append({**q, "etat": e.get("etat"), "reponse": e.get("reponse", ""), "date": e.get("date"), "essais": e.get("essais", 0)})
    weight = {"journal": 0, "preparation": 1, "perso": 2, "classique": 3}
    out.sort(key=lambda q: (min(weight[s["type"]] for s in q["sources"]), q["texte"].casefold()))
    return out


def patch_error(body: dict) -> str | None:
    if "ajouter" in body:
        t = body["ajouter"]
        return None if isinstance(t, str) and 3 <= len(t.strip()) <= 500 else "question invalide"
    if "retirer" in body:
        return None if isinstance(body["retirer"], str) else "question invalide"
    if not isinstance(body.get("key"), str) or not re.fullmatch(r"[0-9a-f]{12}", body["key"]):
        return "question invalide"
    if "etat" in body and body["etat"] is not None and body["etat"] not in ETATS:
        return "état invalide"
    if "reponse" in body and not (isinstance(body["reponse"], str) and len(body["reponse"]) <= 8000):
        return "réponse invalide"
    if "essai" in body and not isinstance(body["essai"], bool):
        return "essai invalide"
    return None


def apply(suivi: dict, body: dict, today: str) -> None:
    bank = suivi.setdefault("banque", {})
    perso, etats = bank.setdefault("perso", []), bank.setdefault("etats", {})
    if "ajouter" in body:
        text = " ".join(body["ajouter"].split())
        if all(key(p["texte"]) != key(text) for p in perso):
            perso.append({"texte": text, "date": today})
        return
    if "retirer" in body:
        bank["perso"] = [p for p in perso if key(p["texte"]) != body["retirer"]]
        etats.pop(body["retirer"], None)
        return
    e = etats.setdefault(body["key"], {})
    if "etat" in body:
        if body["etat"]:
            e["etat"] = body["etat"]
        else:
            e.pop("etat", None)
        e["date"] = today
    if "reponse" in body:
        e["reponse"] = body["reponse"]
    if body.get("essai"):
        e["essais"] = e.get("essais", 0) + 1
        e["date"] = today
    if not any(e.get(k) for k in ("etat", "reponse", "essais")):
        etats.pop(body["key"], None)
