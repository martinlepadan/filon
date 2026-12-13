#!/usr/bin/env python3
"""Filon: a small local server for the internship kanban app.

The data stays in plain files in the data folder (see chemins.py), so the scheduled veille
keeps working without knowing about the app. Nothing is ever sent anywhere: the person decides.
"""

from __future__ import annotations

import csv
import json
import mimetypes
import os
import re
import subprocess
import sys
import tempfile
import threading
import unicodedata
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import affinite  # noqa: E402
from affinite import load_json, write_json  # noqa: E402,F401  (alerte.py uses them from here)

import banque  # noqa: E402
import controle  # noqa: E402
import cv  # noqa: E402
import entreprises  # noqa: E402
import reglages  # noqa: E402
import sauvegarde  # noqa: E402
from chemins import (ANNONCES, CONTACTS, CV_DIR, DATA, DIGESTS, DOC_DIRS, DRAFTS, EN_LIGNE, FICHES,  # noqa: E402
                     JOURNAL, OFFRES, OFFRES_HEADER, PIECES, PROFIL, REPO, STATIC, SUIVI, ensure_data)

PORT = int(os.environ.get("VEILLE_PORT", "8787"))

LOCK = threading.Lock()          # every read-modify-write of the data files
VERIFY_LOCK = threading.Lock()   # one online check at a time
WATCH_LOCK = threading.Lock()    # one reading of the followed companies at a time

ID_RE = re.compile(r"[oc]-[a-z0-9-]+")
STATUSES = ["nouveau", "a_faire", "envoye", "relance", "discussion", "clos"]

# CSV statut label -> kanban column. Anything unknown lands in "nouveau".
STATUS_FROM_CSV = {
    "nouvelle": "nouveau", "nouveau": "nouveau", "à contacter": "nouveau", "a contacter": "nouveau",
    "à faire": "a_faire", "à postuler": "a_faire", "a faire": "a_faire",
    "envoyé": "envoye", "envoyée": "envoye", "postulée": "envoye", "postulé": "envoye", "contacté": "envoye",
    "relancé": "relance", "relancée": "relance",
    "en discussion": "discussion", "entretien": "discussion",
    "clos": "clos", "écartée": "clos", "écarté": "clos", "refusée": "clos", "refus": "clos",
    "sans suite": "clos", "acceptée": "clos", "accepté": "clos", "annonce retirée": "clos",
}
CLOSE_REASONS = {"écartée", "refus", "sans suite", "acceptée", "annonce retirée"}
SKILL_STATES = {"ok", "travail"}
UNKNOWN = re.compile(r"^\s*non (indiqu|précis|mentionn|communiqu)", re.I)


def status_of(csv_label: str) -> str:
    return STATUS_FROM_CSV.get((csv_label or "").strip().lower(), "nouveau")


def csv_label(status: str, kind: str, reason: str | None) -> str:
    if status == "nouveau":
        return "nouvelle" if kind == "offre" else "à contacter"
    if status == "clos":
        return reason if reason in CLOSE_REASONS else "clos"
    return {"a_faire": "à faire", "envoye": "envoyé", "relance": "relancé", "discussion": "en discussion"}[status]


def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def row_id(kind: str, row: dict) -> str:
    """The card id of a CSV row: o-<id> for offers, c-<slug of name> for contacts."""
    return f"o-{(row.get('id') or '').strip()}" if kind == "offre" else f"c-{slug(row.get('nom') or '')}"


def org_key(org: str) -> str:
    """First meaningful word of an organisation name, used to link cards of the same structure."""
    head = re.split(r"[,(]", org)[0]
    for word in re.findall(r"[\wÀ-ÿ'-]+", head):
        w = slug(word)
        if len(w) >= 3 and w not in {"the", "les", "labo", "lab"}:
            return w
    return slug(head)


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    if not path.exists():
        return [], []
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        return list(reader.fieldnames or []), [dict(r) for r in reader]


def write_csv(path: Path, header: list[str], rows: list[dict]) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".csv")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header, delimiter=";", lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def load_suivi() -> dict:
    data = load_json(SUIVI, None)
    if not isinstance(data, dict):
        data = {"last_visit": None}
    data.setdefault("items", {})
    data.setdefault("skills", {})
    return data


def parse_date(text) -> str | None:
    """An ISO day that exists (the veille is an LLM: 2027-02-30 happens), or None."""
    text = (text or "").strip() if isinstance(text, str) else ""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        date.fromisoformat(text)
    except ValueError:
        return None
    return text


def contact_type(affiliation: str) -> str:
    a = affiliation.lower()
    if "académique" in a or "academique" in a:
        return "académique"
    if "privé" in a or "startup" in a or "prive" in a:
        return "privé"
    return ""


# ---------- reading the free text the veille writes ----------

_AMOUNT = r"\d{1,2}[\s  ]?\d{3}|\d{3,4}"   # 950, 1000, 1 000, 12 600 (cents left out)
_PAY = re.compile(
    rf"(?P<a>{_AMOUNT})(?:,\d+)?\s*(?:€|euros?)?\s*(?:à|-|–)\s*(?P<b>{_AMOUNT})(?:,\d+)?\s*(?:€|euros?)"
    rf"|(?P<n>{_AMOUNT})(?:,\d+)?\s*(?:€|euros?)"
)


def parse_pay(*texts: str | None) -> tuple[int | None, int | None]:
    """Monthly pay (min, max) from the first text that states one: fiche first, CSV notes second."""
    for text in texts:
        m = _PAY.search(text or "")
        if not m:
            continue
        yearly = re.match(r"[^.;]{0,25}?(?:par an|/an\b|annuel)", (text or "")[m.end():])

        def num(x: str) -> int:
            n = int(re.sub(r"\D", "", x))
            return int(round(n / 12, -1)) if yearly else n
        if m.group("a"):
            return num(m.group("a")), num(m.group("b"))
        return num(m.group("n")), num(m.group("n"))
    return None, None


def pay_label(lo: int | None, hi: int | None) -> str:
    def fmt(n: int) -> str:
        return f"{n:,}".replace(",", " ")
    if lo is None:
        return "inconnue"
    return f"{fmt(lo)} €" if lo == hi else f"{fmt(lo)} – {fmt(hi)} €"


# the ethics sentence ends at a full stop followed by a capital or a figure (« 1 500 €/mois. », as the
# veille writes the pay next), or at the end (so « S.A. » stays inside)
_ETHICS = re.compile(r"Éthique\s*(✅|⚠️?|⛔)\s*(?:à vérifier)?\s*:?\s*(.*?)(?:\.\s+(?=[A-ZÀ-ÝÉ0-9])|\.?\s*$)", re.S)


def split_notes(notes: str) -> tuple[dict | None, str]:
    """CSV notes -> (ethics {mark, text} or None, the remaining remarks)."""
    ethics = None
    m = _ETHICS.search(notes)
    if m:
        ethics = {"mark": m.group(1).replace("️", ""), "text": m.group(2).strip()}
        notes = (notes[: m.start()] + notes[m.end():]).strip()
    notes = re.sub(r"(^|(?<=\.\s))Rémunération inconnue[^.]*\.?\s*", "", notes).strip()   # the pay fact says it
    # a sentence that is only the amount (« 1 400 €/mois brut. »): the pay fact shows it too
    notes = re.sub(rf"(^|(?<=\.\s))(?:{_AMOUNT})(?:\s*(?:à|-|–)\s*(?:{_AMOUNT}))?\s*€\s*(?:/|par )\s*mois[^.]{{0,20}}\.\s*", "", notes).strip()
    return ethics, notes


LIST_FIELDS = ("missions", "profil", "stack", "bloquants")
TEXT_FIELDS = ("en_bref", "equipe", "debut", "duree", "remuneration", "lieu", "niveau", "langue",
               "candidature", "avantages", "source", "lue_le")


def normalize_fiche(f: dict) -> dict:
    """The veille is an LLM: lists may come as strings, « non indiqué » means nothing. Fix once, here."""
    out = {"lisible": f.get("lisible") is not False, "toujours_ouverte": f.get("toujours_ouverte")}
    for k in LIST_FIELDS:
        v = f.get(k)
        vals = v if isinstance(v, list) else [v] if isinstance(v, str) else []
        out[k] = [str(x).strip() for x in vals
                  if str(x).strip() and not UNKNOWN.match(str(x)) and not re.search(r"non (précis|indiqu)", str(x))]
    for k in TEXT_FIELDS:
        v = f.get(k)
        out[k] = v.strip() if isinstance(v, str) and v.strip() and not UNKNOWN.match(v) else None
    return out


def load_fiches() -> dict:
    data = load_json(FICHES, {})
    offres = data.get("offres", {}) if isinstance(data, dict) else {}
    if not isinstance(offres, dict):
        return {}
    return {k: normalize_fiche(v) for k, v in offres.items() if isinstance(v, dict)}


def flags(text: str, offer_text: str, pay_max: int | None, ethics: dict | None, rules: dict) -> list[str]:
    """Practical problems the offer itself states, named like refusal reasons (hints in the refusal question).

    text includes the fiche's « bloquants », which speak of the student (« sera en M1 ») ;
    offer_text is only what the offer says, the one to read « M1 accepté » or « 4 mois accepté » in.
    rules come from the person's settings (reglages.rules): their period, their level, their pay threshold.
    """
    out = []
    if rules["niveau_fin"] and re.search(rules["niveau_fin"], text, re.I) and not re.search(rules["niveau_ok"], offer_text, re.I):
        out.append("niveau")
    if rules["debut_tot"] and re.search(rules["debut_tot"], text, re.I | re.M):
        out.append("dates")
    if (rules["duree_long"] and re.search(rules["duree_long"], text, re.I)
            and not re.search(rules["duree_ok"], offer_text, re.I | re.M)):
        out.append("duree")
    if pay_max is not None and rules["pay_min"] and pay_max < rules["pay_min"]:
        out.append("paie")
    if re.search(r"hors (zone|des lieux)", text, re.I):
        out.append("lieu")
    if ethics and ethics["mark"] != "✅":
        out.append("ethique")
    return out


def _words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9+]+", slug(title).replace("-", " ")) if len(w) > 2 and w not in
            {"stage", "stagiaire", "intern", "internship", "the", "and", "des", "les", "pour", "with", "f/h", "h/f"}}


def find_duplicates(items: list[dict]) -> None:
    """The same opportunity seen twice (two job boards, a repost): same structure and a close title, or the same link."""
    offers = [i for i in items if i["kind"] == "offre"]
    for i in offers:
        i["doublons"] = []
    for n, a in enumerate(offers):
        wa = _words(a["title"])
        for b in offers[n + 1:]:
            same_url = a["url"] and a["url"].split("?")[0].rstrip("/") == b["url"].split("?")[0].rstrip("/")
            wb = _words(b["title"])
            close = a["orgKey"] == b["orgKey"] and wa and wb and len(wa & wb) / len(wa | wb) >= 0.8
            if same_url or close:
                a["doublons"].append(b["id"])
                b["doublons"].append(a["id"])


_ALSO = re.compile(r"Aussi publiée sur ([^()]+?) \((\d{4}-\d{2}-\d{2})\)")
REPOST_DAYS = 21


def site_of(url: str) -> str:
    host = urlparse(url or "").hostname or ""
    return re.sub(r"^(www|jobs|careers|apply|boards|job-boards)\.", "", host)


def reposts(items: list[dict], notes: dict[str, str]) -> None:
    """When an offer was first seen, and whether it came back weeks later (a repost: the post may be hard
    to fill, or already filled and left online). Sightings: its own date_vue, its duplicates', and the
    « Aussi publiée sur <site> (<date>) » notes the veille writes."""
    offers = {i["id"]: i for i in items if i["kind"] == "offre"}
    for i in offers.values():
        seen = [(i["seen"], site_of(i["url"]))] + [(offers[d]["seen"], site_of(offers[d]["url"])) for d in i["doublons"]]
        seen += [(m[2], m[1].strip()) for m in _ALSO.finditer(notes.get(i["id"], ""))]
        days = sorted({d for d, _ in seen if parse_date(d)})
        i["premiereVue"] = days[0] if days else None
        i["republiee"] = None
        if len(days) >= 2 and (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days >= REPOST_DAYS:
            i["republiee"] = {"premiere": days[0], "derniere": days[-1], "fois": len(days),
                              "sites": sorted({s for _, s in seen if s})}


def build_items(fiches: dict, settings: dict | None = None) -> list[dict]:
    settings = settings or reglages.load()
    rules = reglages.rules(settings)
    items: list[dict] = []
    drafts = {p.stem for p in DRAFTS.glob("*.md")} if DRAFTS.exists() else set()
    _, offres = read_csv(OFFRES)
    all_notes: dict[str, str] = {}
    for r in offres:
        if not (r.get("id") or "").strip().isdigit():
            continue      # the card id goes into HTML attributes and URLs: digits only, like the veille writes them
        oid = row_id("offre", r)
        notes = r.get("notes", "") or ""
        all_notes[oid] = notes
        fiche = fiches.get(oid, {})
        ethics, remarks = split_notes(notes)
        lo, hi = parse_pay(fiche.get("remuneration"), notes)
        deadline_raw = (r.get("date_limite") or "").strip()
        offer_text = "\n".join(filter(None, [notes, r.get("duree"), fiche.get("duree"), fiche.get("debut"), fiche.get("niveau")]))
        items.append({
            "id": oid,
            "kind": "offre",
            "title": r.get("intitule", ""),
            "org": r.get("structure", ""),
            "orgKey": org_key(r.get("structure", "")),
            "place": r.get("lieu", ""),
            "duration": r.get("duree", ""),
            "deadline": parse_date(deadline_raw),
            "deadlineRaw": None if not deadline_raw or UNKNOWN.match(deadline_raw) else deadline_raw,
            "url": r.get("url", ""),
            "score": int(r["note"]) if (r.get("note") or "").strip().isdigit() else None,
            "csvStatus": r.get("statut", ""),
            "project": r.get("projet_a_mettre_en_avant", ""),
            "ethics": ethics,
            "remarks": remarks,
            "payMin": lo, "payMax": hi, "pay": pay_label(lo, hi),
            "flags": flags("\n".join([offer_text, *fiche.get("bloquants", [])]), offer_text, hi, ethics, rules),
            "negociable": bool(reglages.NEGOTIABLE.search(offer_text)),
            "ville": reglages.place_of(fiche.get("lieu") or r.get("lieu", ""), settings),
            "seen": r.get("date_vue", ""),
            "type": "",
        })
    _, contacts = read_csv(CONTACTS)
    for r in contacts:
        prio = (r.get("priorite") or "").strip()
        items.append({
            "id": row_id("contact", r),
            "kind": "contact",
            "title": r.get("nom", ""),
            "org": r.get("affiliation", ""),
            "orgKey": org_key(r.get("affiliation", "")),
            "place": r.get("lieu", ""),
            "paper": r.get("article_recent", ""),
            "hook": r.get("accroche", ""),
            "url": r.get("page_publique", ""),
            "priority": int(prio) if prio.isdigit() else None,
            "csvStatus": r.get("statut", ""),
            "contactDate": r.get("date_contact", ""),
            "remarks": r.get("notes", "") or "",
            "seen": r.get("date_vue", ""),
            "type": contact_type(r.get("affiliation", "")),
        })
    for it in items:
        it["status"] = status_of(it["csvStatus"])
        it["hasDraft"] = it["id"] in drafts
    find_duplicates(items)
    reposts(items, all_notes)
    return items


def apply_answers(items: list[dict], suivi: dict, settings: dict) -> list[dict]:
    """What the recruiter answered (suivi « questions ») beats what the offer said: a pay given by mail,
    a duration accepted. The offer's own figures stay in payOffer."""
    for it in items:
        q = suivi["items"].get(it["id"], {}).get("questions", {})
        amount = (q.get("paie") or {}).get("montant")
        if it["kind"] == "offre" and isinstance(amount, int):
            it["payOffer"] = it["pay"] if it["payMin"] is not None else None
            it["payMin"] = it["payMax"] = amount
            it["pay"] = pay_label(amount, amount)
            it["flags"] = [f for f in it["flags"] if f != "paie"]
            if (settings.get("remuneration_min") or 0) > amount:
                it["flags"].append("paie")
        if (q.get("duree") or {}).get("etat") == "oui":
            it["flags"] = [f for f in it["flags"] if f not in ("duree", "dates")]
    return items


# ---------- what the offers ask for (stats view) ----------

# canonical name <- pattern on a lower-cased stack entry
CANON = [
    ("Python", r"^python"), ("PyTorch", r"pytorch"), ("SQL", r"\bsql\b|postgres|snowflake|bigquery"),
    ("Git", r"^git$"), ("Linux", r"linux"), ("Docker", r"docker"), ("Kubernetes", r"kubernetes"),
    ("TensorFlow", r"tensorflow"), ("JAX", r"\bjax\b"), ("scikit-learn", r"scikit|sklearn"),
    ("Hugging Face", r"hugging ?face"), ("Calcul GPU, HPC", r"\bhpc\b|gpu"), ("Agents LLM", r"agent"),
    ("LLM, IA générative", r"\bllm|genai|ia générative|\bvlm|copilot"),
    ("RAG, recherche d’information", r"retrieval|\brag\b|vectoriel|elasticsearch"),
    ("MLOps, orchestration", r"mlops|mlflow|airflow|\bdbt\b"), ("Cloud", r"cloud|\bgcp\b|\baws\b|azure"),
    ("pandas", r"pandas"), ("R", r"^r$"), ("Java", r"^java$"), ("C, C++", r"^c$|c\+\+"),
    ("Audio, signal", r"signal|audio|wavlm|hubert|codec"), ("Deep learning", r"deep learning"),
    ("Machine learning", r"^(ml|machine learning)$"), ("Statistiques", r"statist"), ("NLP", r"\bnlp\b|spacy"),
    ("Optimisation", r"optimisation|solveur|plne|optuna"),
]


def canon(entry: str) -> str:
    bare = re.sub(r"\s*\(.*?\)", "", entry).strip()
    low = bare.lower()
    return next((name for name, pat in CANON if re.search(pat, low)), bare)


def bucket(text: str | None, rules: list[tuple[str, str]]) -> str:
    return next((label for label, pat in rules if text and re.search(pat, text, re.I)), "non indiqué")


def besoins(items: list[dict], fiches: dict, rules: dict) -> dict:
    offers = [i for i in items if i["kind"] == "offre" and i["id"] in fiches]
    stack: dict[str, set] = {}
    alias: dict[str, str] = {}
    for it in offers:
        for entry in fiches[it["id"]]["stack"]:
            alias[entry] = canon(entry)
            stack.setdefault(alias[entry], set()).add(it["id"])

    def count(field: str, rule_list: list) -> dict:
        labels = [r[0] for r in rule_list] + ["non indiqué"]
        return {label: sum(1 for i in offers if bucket(fiches[i["id"]][field], rule_list) == label) for label in labels}
    return {
        "n": len(offers),
        "alias": alias,   # raw stack entry -> name shown, so the kits use the same names as the stats
        "stack": sorted(({"name": k, "n": len(v), "offers": sorted(v, key=lambda x: int(x[2:]) if x[2:].isdigit() else 0)}
                         for k, v in stack.items()), key=lambda s: (-s["n"], s["name"].lower())),
        "duree": count("duree", rules["duree"]),
        "niveau": count("niveau", rules["niveau"]),
        "debut": count("debut", rules["debut"]),
        "dureeOk": rules["duree"][0][0],        # the label of the bucket « the person's duration is fine »
        "niveauFin": rules["niveau"][1][0],
    }


# ---------- state ----------

def piece_roots(settings: dict) -> list[tuple[Path, int]]:
    """Folders whose files can be attached to an application, with the depth a file must be at.

    The data folder's pieces/ and cv/ list every file. An extra folder named in the settings only lists
    files inside its sub-folders: files lying directly in it (identity papers, say) are left out on purpose.
    """
    roots = [(DATA, 2)]
    extra = Path(settings.get("dossier_pieces") or "").expanduser()
    if settings.get("dossier_pieces") and extra.is_dir():
        roots.append((extra.resolve(), 2))
    return roots


def piece_candidates(settings: dict) -> list[str]:
    out = []
    exts = {".pdf", ".tex", ".md", ".docx", ".odt", ".txt"}
    for root, depth in piece_roots(settings):
        if root == DATA:
            folders = [PIECES, CV_DIR]
        else:
            folders = [p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")
                       and p.resolve() not in (REPO, DATA) and REPO not in p.resolve().parents]
        for folder in (f for f in folders if f.is_dir()):
            out += [str(p.relative_to(root)) for p in folder.rglob("*")
                    if p.is_file() and p.suffix.lower() in exts and len(p.relative_to(root).parts) >= depth]
    return sorted(set(out))


def resolve_piece(rel: str, settings: dict) -> Path | None:
    """A piece path as listed by piece_candidates -> the file, or None if it is not one of them."""
    if rel not in piece_candidates(settings):
        return None
    for root, _ in piece_roots(settings):
        p = (root / rel).resolve()
        if root in p.parents and p.is_file():
            return p
    return None


def doc_sources(item_id: str) -> tuple[str, set[str]]:
    """What a document about this card may rightly draw from: the CV, the profile, the settings, the ad
    (row, fiche, kept text), the recruiter's answers and every interview journal. And the tools known:
    those of the CV and the profile, and the ones marked « acquis » in the stats view."""
    suivi = load_suivi()
    kind, path = ("offre", OFFRES) if item_id.startswith("o-") else ("contact", CONTACTS)
    row = next((r for r in read_csv(path)[1] if row_id(kind, r) == item_id), {})
    ad = ANNONCES / f"{item_id}.txt"
    own = cv.text() + "\n" + (PROFIL.read_text(encoding="utf-8") if PROFIL.exists() else "")
    journals = [j for e in suivi["items"].values() for j in e.get("journal", []) or []]
    parts = [own, json.dumps(reglages.load(), ensure_ascii=False), " ".join(str(v) for v in row.values()),
             json.dumps(load_fiches().get(item_id, {}), ensure_ascii=False), ad.read_text(encoding="utf-8") if ad.exists() else "",
             json.dumps(suivi["items"].get(item_id, {}).get("questions", {})), json.dumps(journals, ensure_ascii=False)]
    tools = set(cv.skills_in(own + "\n" + json.dumps(journals, ensure_ascii=False), CANON))
    tools |= {name for name, etat in suivi["skills"].items() if etat == "ok"}
    return "\n".join(parts), tools


def check_document(text: str, kind: str, item_id: str) -> dict:
    sources, tools = doc_sources(item_id)
    return controle.check(text, kind, sources, tools, CANON)


def annonces() -> dict:
    """{"o-12": "2026-12-11T09:12:03"}: ads whose text is kept, and since when."""
    return {p.stem: datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")
            for p in ANNONCES.glob("*.txt")} if ANNONCES.exists() else {}


def save_annonce(item_id: str, text: str) -> None:
    ANNONCES.mkdir(exist_ok=True)
    (ANNONCES / f"{item_id}.txt").write_text(text.strip() + "\n", encoding="utf-8")


def watch_state() -> dict:
    data = entreprises.load()
    return {**data, "suivies": entreprises.followed(data), "sites": entreprises.ATS_LABEL}


def docs() -> dict:
    """{"kit": {"o-17": "2026-12-11T09:12:03"}, "entretien": {...}}: documents the veille has written, and when."""
    return {kind: {p.stem: datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds") for p in folder.glob("*.md")}
            if folder.exists() else {} for kind, folder in DOC_DIRS.items()}


def items_now(settings: dict, suivi: dict, fiches: dict | None = None) -> list[dict]:
    return apply_answers(build_items(load_fiches() if fiches is None else fiches, settings), suivi, settings)


def board_state() -> dict:
    """What a swipe changes, without the heavy parts of state()."""
    gouts, settings, suivi = affinite.load_gouts(), reglages.load(), load_suivi()
    return {"gouts": gouts, "affinity": affinite.compute(gouts), "items": items_now(settings, suivi), "suivi": suivi}


def state() -> dict:
    gouts, tags, fiches, settings, suivi = affinite.load_gouts(), affinite.load_tags(), load_fiches(), reglages.load(), load_suivi()
    items = items_now(settings, suivi, fiches)
    return {
        "gouts": gouts,
        "tags": tags,
        "fiches": fiches,
        "affinity": affinite.compute(gouts, tags),
        "today": date.today().isoformat(),
        "items": items,
        "suivi": suivi,
        "digests": sorted((p.name for p in DIGESTS.glob("*.md")), reverse=True) if DIGESTS.exists() else [],
        "pieces": piece_candidates(settings),
        "besoins": besoins(items, fiches, reglages.rules(settings)),
        "online": load_json(EN_LIGNE, {"offres": {}}),
        "docs": docs(),
        "annonces": annonces(),
        "banque": banque.build(suivi, items, DOC_DIRS["entretien"]),
        "entreprises": watch_state(),
        "reglages": settings,
        "periode": reglages.period_label(settings),
        "cv": cv.info(),
        "veille": load_json(JOURNAL, {"passages": []}),
        "dataDir": str(DATA),
    }


# ---------- writes ----------

def set_csv_status(item_id: str, status: str, reason: str | None) -> None:
    kind, path = ("offre", OFFRES) if item_id.startswith("o-") else ("contact", CONTACTS)
    header, rows = read_csv(path)
    for r in rows:
        if row_id(kind, r) == item_id:
            r["statut"] = csv_label(status, kind, reason)
            if kind == "contact" and status == "envoye" and not (r.get("date_contact") or "").strip():
                r["date_contact"] = date.today().isoformat()
    write_csv(path, header, rows)


def apply_status(entry: dict, item_id: str, status: str, reason: str | None) -> None:
    """The one way to move a card: suivi entry and CSV together."""
    entry["closeReason"] = reason if status == "clos" else None
    set_csv_status(item_id, status, reason)


def current_status(item_id: str) -> str | None:
    kind, path = ("offre", OFFRES) if item_id.startswith("o-") else ("contact", CONTACTS)
    row = next((r for r in read_csv(path)[1] if row_id(kind, r) == item_id), None)
    return status_of(row.get("statut", "")) if row else None


def item_patch_error(item_id: str, body: dict) -> str | None:
    """Why a card update is refused, or None. Checked before anything is written."""
    if "status" in body:
        if body["status"] not in STATUSES:
            return "statut inconnu"
        if current_status(item_id) is None:
            return "fiche introuvable"
    c = body.get("coches")
    if "coches" in body and not (isinstance(c, dict) and all(
            k in DOC_DIRS and isinstance(v, list) and all(isinstance(x, str) for x in v) for k, v in c.items())):
        return "cases invalides"
    d = body.get("demandes")
    if "demandes" in body and not (isinstance(d, dict) and all(
            k in DOC_DIRS and (v is None or (isinstance(v, str) and parse_date(v[:10]))) for k, v in d.items())):
        return "demande invalide"
    add = body.get("historyAdd")
    if add and not (isinstance(add, dict) and isinstance(add.get("text"), str) and parse_date(add.get("date"))):
        return "entrée d'historique invalide"
    q = body.get("questions")
    if "questions" in body and not (isinstance(q, dict) and all(question_ok(k, v) for k, v in q.items())):
        return "réponse invalide"
    n = body.get("nextAction")
    if "nextAction" in body and n is not None and not (isinstance(n, dict) and parse_date(n.get("date"))
                                                         and isinstance(n.get("label", ""), str) and len(n.get("label", "")) <= 200):
        return "prochaine action invalide"
    if "notes" in body and not (isinstance(body["notes"], str) and len(body["notes"]) <= 50_000):
        return "notes invalides"
    if "pieces" in body and not (isinstance(body["pieces"], list) and all(isinstance(x, str) for x in body["pieces"])):
        return "pièces invalides"
    if "links" in body and not (isinstance(body["links"], list) and all(isinstance(x, str) and ID_RE.fullmatch(x) for x in body["links"])):
        return "liens invalides"
    j = body.get("journalAdd")
    if j and not (isinstance(j, dict) and parse_date(j.get("date")) and all(
            isinstance(j.get(k, ""), str) and len(j.get(k, "")) <= 4000 for k in JOURNAL_FIELDS)
            and any((j.get(k) or "").strip() for k in JOURNAL_FIELDS)):
        return "entrée de journal invalide"
    return None


QUESTION_STATES = {"posee", "oui", "non", "repondue"}
JOURNAL_FIELDS = ("questions", "coince", "ressenti")


def question_ok(kind: str, v) -> bool:
    """suivi « questions »: what was asked to the recruiter (duration, pay) and what they answered."""
    if kind not in ("duree", "paie"):
        return False
    if v is None:
        return True
    if not (isinstance(v, dict) and v.get("etat") in QUESTION_STATES and parse_date(v.get("date"))):
        return False
    m = v.get("montant")
    return m is None or (kind == "paie" and isinstance(m, int) and not isinstance(m, bool) and 0 <= m <= 20000)


# the last sentence of the notes of an offer added in the app: the veille looks for them to write the fiche
ORIGINS = {None: "Ajoutée à la main.", "capture": "Ajoutée depuis le navigateur.", "entreprises": "Repérée chez une entreprise suivie."}


def add_offer(body: dict) -> tuple[str | None, str | None]:
    """« Ajouter une offre » by hand -> (new id, None) or (None, error). Same row format as the veille's."""
    def txt(k, n=300):
        v = body.get(k)
        return " ".join(v.split())[:n] if isinstance(v, str) else ""
    title, org = txt("intitule"), txt("structure")
    if not title or not org:
        return None, "l'intitulé et la structure sont obligatoires"
    url = txt("url", 1000)
    if url and not re.match(r"https?://", url):
        return None, "le lien doit commencer par http:// ou https://"
    note = txt("note", 1)
    if note and note not in "12345":
        return None, "note invalide (de 1 à 5)"
    ensure_data()
    header, rows = read_csv(OFFRES)
    header = header or OFFRES_HEADER
    new = max([int(r["id"]) for r in rows if (r.get("id") or "").strip().isdigit()] + [0]) + 1
    pay = txt("remuneration", 120)
    origin = ORIGINS.get(body.get("origine"), ORIGINS[None])
    notes = " ".join(x for x in (f"Rémunération : {pay}." if pay else "", txt("notes", 2000), origin) if x)
    rows.append({"id": str(new), "date_vue": date.today().isoformat(), "structure": org, "intitule": title,
                 "lieu": txt("lieu", 120), "duree": txt("duree", 120), "date_limite": txt("date_limite", 60), "url": url,
                 "note": note, "statut": "nouvelle", "projet_a_mettre_en_avant": "", "notes": notes})
    write_csv(OFFRES, header, rows)
    ad = body.get("texte_annonce")
    if isinstance(ad, str) and ad.strip():
        save_annonce(f"o-{new}", ad[:200_000])
    if url:                           # found at a followed company: it is in the board now
        data = entreprises.load()
        if url in data["trouvees"]:
            data["trouvees"][url]["etat"] = "ajoutee"
            write_json(entreprises.ENTREPRISES, data)
    return f"o-{new}", None


def safe_path(folder: Path, item_id: str) -> Path:
    if not ID_RE.fullmatch(item_id):
        raise ValueError("bad id")
    return folder / f"{item_id}.md"


class Handler(BaseHTTPRequestHandler):
    server_version = "Filon/1.0"

    def log_message(self, fmt, *args):  # quiet
        pass

    # --- helpers
    def send(self, body: bytes, ctype: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data, code=200):
        self.send(json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", code)

    def send_text(self, text: str, ctype="text/plain; charset=utf-8", code=200):
        self.send(text.encode("utf-8"), ctype, code)

    def read_body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        body = json.loads(self.rfile.read(n).decode("utf-8"))
        if not isinstance(body, dict):
            raise ValueError("body must be an object")
        return body

    def same_origin(self) -> bool:
        origin = self.headers.get("Origin")
        return origin is None or origin in {f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}"}

    def local_host(self) -> bool:
        """Refuse other host names (DNS rebinding): only localhost and 127.0.0.1 on our port."""
        return self.headers.get("Host", "") in {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}

    # --- GET
    def do_GET(self):
        if not self.local_host():
            return self.send_text("Hôte refusé", code=403)
        path = unquote(urlparse(self.path).path)
        if path == "/api/ping":
            return self.send_json({"ok": True})
        if path == "/api/state":
            with LOCK:
                return self.send_json(state())
        if path.startswith("/api/digest/"):
            name = path.rsplit("/", 1)[-1]
            p = DIGESTS / name
            if not re.fullmatch(r"[\w.-]+\.md", name) or not p.exists():
                return self.send_json({"error": "introuvable"}, 404)
            return self.send_text(p.read_text(encoding="utf-8"))
        m = re.fullmatch(r"/api/(draft|doc/kit|doc/entretien)/([^/]+)", path)
        if m:
            folder = DRAFTS if m[1] == "draft" else DOC_DIRS[m[1].split("/")[1]]
            try:
                p = safe_path(folder, m[2])
            except ValueError:
                return self.send_json({"error": "id invalide"}, 400)
            text = p.read_text(encoding="utf-8") if p.exists() else None
            kind = "brouillon" if m[1] == "draft" else m[1].split("/")[1]
            with LOCK:
                check = check_document(text, kind, m[2]) if text else None
            return self.send_json({"text": text, "controle": check})
        m = re.fullmatch(r"/api/annonce/([^/]+)", path)
        if m:
            if not ID_RE.fullmatch(m[1]):
                return self.send_json({"error": "id invalide"}, 400)
            p = ANNONCES / f"{m[1]}.txt"
            return self.send_json({"text": p.read_text(encoding="utf-8") if p.exists() else None})
        if path == "/api/profil":
            return self.send_json({"text": PROFIL.read_text(encoding="utf-8") if PROFIL.exists() else ""})
        if path == "/api/cv":
            return self.send_json({**cv.info(), "texte": cv.text(), "competences": cv.skills_in(cv.text(), CANON)})
        return self.send_static(path)

    def send_static(self, path: str):
        rel = "index.html" if path in {"/", ""} else path.lstrip("/")
        p = (STATIC / rel).resolve()
        if STATIC not in p.parents or not p.is_file():
            return self.send_text("Introuvable", code=404)
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype == "application/javascript":
            ctype += "; charset=utf-8"
        return self.send(p.read_bytes(), ctype)

    # --- POST
    def do_POST(self):
        if not self.local_host() or not self.same_origin():
            return self.send_json({"error": "origine refusée"}, 403)
        path = unquote(urlparse(self.path).path)
        if path == "/api/cv":             # a file, not JSON
            return self.post_cv_file()
        try:
            body = self.read_body()
        except (ValueError, json.JSONDecodeError):
            return self.send_json({"error": "JSON invalide"}, 400)
        if path == "/api/verifier":       # slow (network): outside the data lock
            return self.post_verifier()
        if path == "/api/entreprises/verifier":
            return self.post_watch()
        routes = {
            "/api/visit": self.post_visit, "/api/item/": self.post_item, "/api/swipe/": self.post_swipe,
            "/api/draft/": self.post_draft, "/api/profil": self.post_profil, "/api/open": self.post_open,
            "/api/skill": self.post_skill, "/api/reglages": self.post_reglages, "/api/cv-texte": self.post_cv_text,
            "/api/offre": self.post_offre, "/api/annonce/": self.post_annonce, "/api/banque": self.post_banque,
            "/api/entreprises": self.post_entreprises,
        }
        for prefix, handler in routes.items():
            if path == prefix or (prefix.endswith("/") and path.startswith(prefix)):
                with LOCK:
                    sauvegarde.daily()      # a copy of the data before the first change of the day
                    return handler(path.rsplit("/", 1)[-1], body)
        return self.send_json({"error": "route inconnue"}, 404)

    def post_visit(self, _, body):
        suivi = load_suivi()
        suivi["last_visit"] = datetime.now().isoformat(timespec="seconds")
        write_json(SUIVI, suivi)
        return self.send_json({"ok": True})

    def post_item(self, item_id, body):
        if not ID_RE.fullmatch(item_id):
            return self.send_json({"error": "id invalide"}, 400)
        error = item_patch_error(item_id, body)
        if error:   # nothing is written unless the whole patch is valid
            return self.send_json({"error": error}, 400)
        suivi = load_suivi()
        entry = suivi["items"].setdefault(item_id, {})
        if "status" in body:
            apply_status(entry, item_id, body["status"], body.get("closeReason"))
        for key in ("nextAction", "notes", "pieces", "links", "coches"):
            if key in body:
                entry[key] = body[key]
        if "demandes" in body:
            entry["demandes"] = {k: v for k, v in {**entry.get("demandes", {}), **body["demandes"]}.items() if v}
        if "questions" in body:
            entry["questions"] = {k: v for k, v in {**entry.get("questions", {}), **body["questions"]}.items() if v}
            if not entry["questions"]:
                del entry["questions"]
        j = body.get("journalAdd")
        if j:
            entry.setdefault("journal", []).append({"date": j["date"], **{k: (j.get(k) or "").strip() for k in JOURNAL_FIELDS}})
        if "journalRemove" in body:
            jl = entry.get("journal", [])
            idx = body["journalRemove"]
            if isinstance(idx, int) and 0 <= idx < len(jl):
                jl.pop(idx)
        add = body.get("historyAdd")
        if add:
            entry.setdefault("history", []).append({"date": add["date"], "text": add["text"]})
        if "historyRemove" in body:
            hist = entry.get("history", [])
            idx = body["historyRemove"]
            if isinstance(idx, int) and 0 <= idx < len(hist):
                hist.pop(idx)
        write_json(SUIVI, suivi)
        return self.send_json({"ok": True, "entry": entry})

    def post_swipe(self, item_id, body):
        if not re.fullmatch(r"o-[0-9]+", item_id):
            return self.send_json({"error": "id invalide"}, 400)
        gouts = affinite.load_gouts()
        swipes = gouts["swipes"]
        suivi = load_suivi()
        entry = suivi["items"].setdefault(item_id, {})
        today = date.today().isoformat()
        if body.get("undo"):
            old = swipes.pop(item_id, None)
            if old and old.get("closed"):
                # the swipe closed a card that was in "nouveau": put it back, and drop the history line it wrote
                apply_status(entry, item_id, "nouveau", None)
                hist = entry.get("history", [])
                mine = [i for i, h in enumerate(hist) if h.get("auto") == "tri"]
                if mine:
                    hist.pop(mine[-1])
                elif hist and hist[-1].get("text") == "Écartée au tri":   # written before the marker existed
                    hist.pop()
                write_json(SUIVI, suivi)
        elif "choice" in body:
            choice = body["choice"]
            if choice not in affinite.CHOICES or item_id in swipes:
                return self.send_json({"error": "choix refusé"}, 400)
            current = current_status(item_id)
            if current is None:
                return self.send_json({"error": "offre introuvable"}, 404)
            rec = {"choice": choice, "reasons": [], "date": today, "explore": bool(body.get("explore"))}
            if choice == "non" and current == "nouveau":
                rec["closed"] = True
                apply_status(entry, item_id, "clos", "écartée")
                entry.setdefault("history", []).append({"date": today, "text": "Écartée au tri", "auto": "tri"})
                write_json(SUIVI, suivi)
            swipes[item_id] = rec
        elif "reasons" in body or "note" in body:
            if item_id not in swipes:
                return self.send_json({"error": "swipe introuvable"}, 400)
            if isinstance(body.get("reasons"), list):
                swipes[item_id]["reasons"] = [r for r in body["reasons"] if r in affinite.REASONS]
            if isinstance(body.get("note"), str):
                note = " ".join(body["note"].split())[:300]
                if note:
                    swipes[item_id]["note"] = note
                else:
                    swipes[item_id].pop("note", None)
            affinite.save_gouts(gouts)
            return self.send_json({"gouts": gouts, "affinity": affinite.compute(gouts)})
        else:
            return self.send_json({"error": "requête vide"}, 400)
        affinite.save_gouts(gouts)
        return self.send_json(board_state())

    def post_draft(self, item_id, body):
        try:
            p = safe_path(DRAFTS, item_id)
        except ValueError:
            return self.send_json({"error": "id invalide"}, 400)
        text = body.get("text", "")
        if not isinstance(text, str):
            return self.send_json({"error": "brouillon invalide"}, 400)
        DRAFTS.mkdir(exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return self.send_json({"ok": True, "controle": check_document(text, "brouillon", item_id) if text.strip() else None})

    def post_profil(self, _, body):
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            return self.send_json({"error": "profil vide"}, 400)
        PROFIL.write_text(text, encoding="utf-8")
        return self.send_json({"ok": True})

    def post_open(self, _, body):
        p = resolve_piece(str(body.get("path", "")), reglages.load())
        if p is None:
            return self.send_json({"error": "fichier refusé"}, 400)
        subprocess.Popen(["xdg-open", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return self.send_json({"ok": True})

    def post_skill(self, _, body):
        name, etat = body.get("name"), body.get("etat")
        if not isinstance(name, str) or not name.strip() or (etat is not None and etat not in SKILL_STATES):
            return self.send_json({"error": "compétence invalide"}, 400)
        suivi = load_suivi()
        if etat:
            suivi["skills"][name.strip()] = etat
        else:
            suivi["skills"].pop(name.strip(), None)
        write_json(SUIVI, suivi)
        return self.send_json({"skills": suivi["skills"]})

    def post_reglages(self, _, body):
        settings, error = reglages.clean(body.get("reglages"))
        if error:
            return self.send_json({"error": error}, 400)
        skills = body.get("competences") or []
        if not (isinstance(skills, list) and all(isinstance(x, str) and len(x) <= 80 for x in skills)):
            return self.send_json({"error": "compétences invalides"}, 400)
        reglages.save(settings)
        if skills:
            suivi = load_suivi()
            for name in skills:
                suivi["skills"].setdefault(name.strip(), "ok")
            write_json(SUIVI, suivi)
        wrote = False
        if body.get("regenerer_profil") or not PROFIL.exists():
            if PROFIL.exists():
                sauvegarde.keep_copy(PROFIL)
            PROFIL.write_text(reglages.profil_markdown(settings, cv.info()), encoding="utf-8")
            wrote = True
        return self.send_json({"reglages": settings, "periode": reglages.period_label(settings), "profilEcrit": wrote,
                               "skills": load_suivi()["skills"]})

    def post_cv_file(self):
        if not self.local_host() or not self.same_origin():
            return self.send_json({"error": "origine refusée"}, 403)
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= cv.MAX_BYTES:
            return self.send_json({"error": "fichier vide ou trop lourd (15 Mo au plus)"}, 400)
        name = unquote(self.headers.get("X-Filename") or "cv")
        data = self.rfile.read(n)
        with LOCK:
            sauvegarde.daily()
            info, error = cv.save_upload(name, data)
        if error:
            return self.send_json({"error": error}, 400)
        return self.send_json({**info, "texte": cv.text(), "competences": cv.skills_in(cv.text(), CANON)})

    def post_cv_text(self, _, body):
        text = body.get("texte")
        if not isinstance(text, str) or len(text) > 200_000:
            return self.send_json({"error": "texte invalide"}, 400)
        cv.save_text(text)
        return self.send_json({**cv.info(), "competences": cv.skills_in(text, CANON)})

    def post_offre(self, _, body):
        new_id, error = add_offer(body)
        if error:
            return self.send_json({"error": error}, 400)
        return self.send_json({"id": new_id, **board_state()})

    def post_annonce(self, item_id, body):
        text = body.get("texte")
        if not ID_RE.fullmatch(item_id) or current_status(item_id) is None:
            return self.send_json({"error": "fiche introuvable"}, 404)
        if not isinstance(text, str) or not text.strip() or len(text) > 200_000:
            return self.send_json({"error": "texte invalide"}, 400)
        save_annonce(item_id, text)
        return self.send_json({"annonces": annonces()})

    def post_banque(self, _, body):
        error = banque.patch_error(body)
        if error:
            return self.send_json({"error": error}, 400)
        suivi = load_suivi()
        banque.apply(suivi, body, date.today().isoformat())
        write_json(SUIVI, suivi)
        items = items_now(reglages.load(), suivi)
        return self.send_json({"banque": banque.build(suivi, items, DOC_DIRS["entretien"]), "suivi": suivi})

    def post_entreprises(self, _, body):
        data = entreprises.load()
        today = date.today().isoformat()
        if "ajouter" in body:
            found = entreprises.detect(body["ajouter"]) if isinstance(body["ajouter"], str) else None
            if not found:
                return self.send_json({"error": "adresse non reconnue : il faut une page carrière Ashby, Greenhouse, Lever, "
                                                "Workable ou SmartRecruiters"}, 400)
            name = body.get("nom") if isinstance(body.get("nom"), str) and body["nom"].strip() else found[1]
            if all((c["ats"], c["slug"].lower()) != (found[0], found[1].lower()) for c in data["entreprises"]):
                data["entreprises"].append({"nom": " ".join(name.split())[:80], "ats": found[0], "slug": found[1], "ajoutee_le": today})
        elif "retirer" in body:
            data["entreprises"] = [c for c in data["entreprises"] if f"{c['ats']}:{c['slug'].lower()}" != body["retirer"]]
        elif "trouvee" in body:
            f = data["trouvees"].get(body["trouvee"]) if isinstance(body["trouvee"], str) else None
            if not f or body.get("etat") not in ("nouvelle", "ignoree"):
                return self.send_json({"error": "offre introuvable"}, 400)
            f["etat"] = body["etat"]
        else:
            return self.send_json({"error": "requête vide"}, 400)
        write_json(entreprises.ENTREPRISES, data)
        return self.send_json({"entreprises": watch_state()})

    def post_watch(self):
        if not WATCH_LOCK.acquire(blocking=False):
            return self.send_json({"error": "une vérification est déjà en cours"}, 409)
        try:
            entreprises.run(lock=LOCK)
        finally:
            WATCH_LOCK.release()
        return self.send_json({"entreprises": watch_state()})

    def post_verifier(self):
        import verifier
        if not VERIFY_LOCK.acquire(blocking=False):
            return self.send_json({"error": "une vérification est déjà en cours"}, 409)
        try:
            data = verifier.run()
        finally:
            VERIFY_LOCK.release()
        return self.send_json({"online": data})


def main():
    ensure_data()
    sauvegarde.daily()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Filon : http://localhost:{PORT} (données : {DATA})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
