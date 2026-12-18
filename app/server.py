#!/usr/bin/env python3
"""Filon: a small local server for the internship kanban app.

The data stays in plain files in the data folder (see chemins.py), so the scheduled veille
keeps working without knowing about the app. Nothing is ever sent anywhere: the person decides.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
import unicodedata
from datetime import date, datetime
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import affinite  # noqa: E402
from affinite import FichierIllisible, load_json, write_json, write_text_atomic  # noqa: E402,F401  (alerte.py uses them from here)

import banque  # noqa: E402
import controle  # noqa: E402
import cv  # noqa: E402
import entreprises  # noqa: E402
import reglages  # noqa: E402
import sauvegarde  # noqa: E402
from chemins import (ANNONCES, CONTACTS, CV_DIR, DATA, DIGESTS, DOC_DIRS, DRAFTS, EN_LIGNE, FICHES, GOUTS,  # noqa: E402
                     JOURNAL, OFFRES, OFFRES_HEADER, PIECES, PROFIL, REGLAGES, REPO, STATIC, SUIVI, ensure_data)
from verrou import Verrous, VerrouOccupe  # noqa: E402

PORT = int(os.environ.get("VEILLE_PORT", "8787"))

LOCK = threading.Lock()          # every read-modify-write of the data files
DATA_LOCK = Verrous(LOCK)        # LOCK and the file lock shared with the veille's scripts (verrou.py)
VERIFY_LOCK = threading.Lock()   # one online check at a time
WATCH_LOCK = threading.Lock()    # one reading of the followed companies at a time

ID_RE = re.compile(r"[oc]-[a-z0-9-]+")
STATUSES = ["nouveau", "a_faire", "envoye", "relance", "discussion", "clos"]

def fold(text: str) -> str:
    """Lower case, no accents (NFC or NFD alike), no final punctuation, single spaces."""
    t = "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c))
    return " ".join(t.lower().split()).strip(" .!;:,")


# CSV statut label (folded) -> kanban column. An empty label is « nouveau »; see status_of for the rest.
STATUS_FROM_CSV = {
    "nouvelle": "nouveau", "nouveau": "nouveau", "a contacter": "nouveau",
    "a faire": "a_faire", "a postuler": "a_faire",
    "envoye": "envoye", "envoyee": "envoye", "postulee": "envoye", "postule": "envoye", "contacte": "envoye",
    "contactee": "envoye", "en attente": "envoye", "candidature envoyee": "envoye",
    "relance": "relance", "relancee": "relance",
    "en discussion": "discussion", "entretien": "discussion", "discussion": "discussion",
    "clos": "clos", "close": "clos", "ecartee": "clos", "ecarte": "clos", "refusee": "clos", "refuse": "clos",
    "refus": "clos", "sans suite": "clos", "acceptee": "clos", "accepte": "clos", "annonce retiree": "clos",
}
# a label that only starts like a known one (« refusé par mail », « entretien prévu le 3 »)
STATUS_PREFIXES = [("refus", "clos"), ("ecart", "clos"), ("accept", "clos"), ("sans suite", "clos"), ("abandon", "clos"),
                   ("annonce retir", "clos"), ("clos", "clos"), ("relanc", "relance"), ("entretien", "discussion"),
                   ("en discussion", "discussion"), ("envoy", "envoye"), ("postul", "envoye"), ("contacte", "envoye"),
                   ("en attente", "envoye"), ("a faire", "a_faire"), ("a postuler", "a_faire"), ("nouve", "nouveau")]
UNKNOWN_STATUS = "a_faire"   # an unreadable label: in sight, not in the sorting pile; the card says why
CLOSE_REASONS = {"écartée", "refus", "sans suite", "acceptée", "annonce retirée"}
SKILL_STATES = {"ok", "travail"}
UNKNOWN = re.compile(r"^\s*non (indiqu|précis|mentionn|communiqu)", re.I)
COCHE_KEYS = set(DOC_DIRS) | {"convention"}     # check-lists of a card: kit, entretien, the internship agreement


def known_status(csv_label: str) -> str | None:
    f = fold(csv_label)
    if not f:
        return "nouveau"
    return STATUS_FROM_CSV.get(f) or next((col for pre, col in STATUS_PREFIXES if f.startswith(pre)), None)


def status_of(csv_label: str) -> str:
    return known_status(csv_label) or UNKNOWN_STATUS


def csv_label(status: str, kind: str, reason: str | None) -> str:
    if status == "nouveau":
        return "nouvelle" if kind == "offre" else "à contacter"
    if status == "clos":
        return reason if reason in CLOSE_REASONS else "clos"
    return {"a_faire": "à faire", "envoye": "envoyé", "relance": "relancé", "discussion": "en discussion"}[status]


@lru_cache(maxsize=8192)
def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def row_id(kind: str, row: dict) -> str:
    """The card id of a CSV row: o-<id> for offers, c-<slug of name> for contacts."""
    return f"o-{(row.get('id') or '').strip()}" if kind == "offre" else f"c-{slug(row.get('nom') or '')}"


def org_key(org: str) -> str:
    """First meaningful word of an organisation name, used to link cards of the same structure."""
    head = re.split(r"[,(]", org or "")[0]
    for word in re.findall(r"[\wÀ-ÿ'-]+", head):
        w = slug(word)
        if len(w) >= 3 and w not in {"the", "les", "labo", "lab"}:
            return w
    return slug(head)


# ---------- the CSV files, read as they are (a spreadsheet, a hand edit, an LLM) ----------

class Conflit(Exception):
    """A change refused because the data are ambiguous or changed elsewhere (HTTP 409)."""

    def __init__(self, message: str, **extra):
        super().__init__(message)
        self.extra = extra


CSV_PROBLEMES: dict[str, list[dict]] = {}     # file name -> what its last reading found
MAX_LINE_PROBLEMS = 20


def problem(fichier: str, code: str, message: str, grave: bool = False, **more) -> dict:
    """One entry of /api/state « dataErrors »."""
    return {"fichier": fichier, "code": code, "grave": grave, "message": message, **more}


def read_table(path: Path) -> tuple[list[str], list[dict], list[int]]:
    """(header, rows, line number of each row). Never fails on the content, never loses a value:
    a BOM, Windows-1252, a spreadsheet's « , » are read; a short row gets empty values; the extra fields
    of a long row (a « ; » not protected) go back into the last column. Each oddity is noted in CSV_PROBLEMES."""
    name, found = path.name, []
    CSV_PROBLEMES[name] = found
    if not path.exists():
        return [], [], []
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
        found.append(problem(name, "encodage", f"{name} n'est pas en UTF-8 (fichier enregistré par Excel ?) : Filon le lit en "
                             "Windows-1252 et le réécrira en UTF-8 à la prochaine modification."))
    if raw.startswith(b"\xef\xbb\xbf"):
        found.append(problem(name, "bom", f"{name} commence par une marque BOM (fichier réenregistré par un tableur ?) : "
                             "relu sans problème, elle disparaîtra à la prochaine modification."))
    first = text.split("\n", 1)[0]
    delim = ";" if ";" in first else "," if "," in first else "\t" if "\t" in first else ";"
    if delim != ";":
        found.append(problem(name, "separateur", f"{name} utilise « {'tabulation' if delim == chr(9) else delim} » comme séparateur "
                             "(fichier réenregistré par un tableur ?) : Filon le relit, et le réécrira avec « ; » à la prochaine modification."))
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim)
    header = [h.strip() for h in next(reader, [])]
    rows, lines, odd = [], [], 0
    for rec in reader:
        if not rec or not any(x.strip() for x in rec):
            continue
        line, n = reader.line_num, len(rec)
        if n < len(header):
            rec = rec + [""] * (len(header) - n)
            odd += 1
            if odd <= MAX_LINE_PROBLEMS:
                found.append(problem(name, "ligne_courte", f"{name}, ligne {line} : {n} champ{'s' if n > 1 else ''} au lieu de "
                                     f"{len(header)}. Les valeurs manquantes sont lues vides.", ligne=line))
        elif n > len(header) and header:
            rec = rec[:len(header) - 1] + [";".join(rec[len(header) - 1:])]
            odd += 1
            if odd <= MAX_LINE_PROBLEMS:
                found.append(problem(name, "ligne_longue", f"{name}, ligne {line} : {n} champs au lieu de {len(header)} "
                                     f"(un « ; » non protégé ?). La fin de la ligne est gardée dans « {header[-1]} », rien n'est perdu.",
                                     ligne=line))
        rows.append(dict(zip(header, rec)))
        lines.append(line)
    if odd > MAX_LINE_PROBLEMS:
        found.append(problem(name, "lignes", f"{name} : {odd - MAX_LINE_PROBLEMS} autres lignes n'ont pas le bon nombre de champs."))
    return header, rows, lines


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    header, rows, _ = read_table(path)
    return header, rows


def write_csv(path: Path, header: list[str], rows: list[dict]) -> None:
    """Atomic, with « ; » and UTF-8. A column a row has but the header lacks is added: nothing is dropped."""
    header = list(header)
    for r in rows:
        header += [k for k in r if k and k not in header]
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".csv")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";", lineterminator="\n")
            w.writerow(header)
            w.writerows([("" if r.get(h) is None else r.get(h)) for h in header] for r in rows)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def matching_rows(kind: str, rows: list[dict], item_id: str) -> list[dict]:
    return [r for r in rows if row_id(kind, r) == item_id]


def one_row(kind: str, rows: list[dict], item_id: str, path: Path) -> dict | None:
    """The row of a card, None if there is none; Conflit if several rows have that id."""
    found = matching_rows(kind, rows, item_id)
    if len(found) > 1:
        raise Conflit(f"{path.name} : {len(found)} lignes ont l'identifiant {item_id}. Filon ne modifie aucune des deux "
                      "tant que le doublon reste : corrige le fichier (ou demande-le à la veille).", doublon=item_id)
    return found[0] if found else None


SUIVI_VERSION = 1


def _suivi_problem(data: dict) -> str | None:
    if not isinstance(data.get("items", {}), dict) or any(not isinstance(v, dict) for v in data.get("items", {}).values()):
        return "« items » n'est pas un objet de fiches"
    if not isinstance(data.get("skills", {}), dict):
        return "« skills » n'est pas un objet"
    if not isinstance(data.get("banque", {}), dict):
        return "« banque » n'est pas un objet"
    v = data.get("version", 0)
    if not isinstance(v, int) or v > SUIVI_VERSION:
        return f"version {v} inconnue (Filon trop ancien ?)"
    return None


def migrer(suivi: dict) -> dict:
    """Older suivi.json -> the current form. Version 0 (no number) and 1 have the same form: only
    the number is added. A future change of form gets its step here, so old files keep working."""
    suivi["version"] = SUIVI_VERSION
    return suivi


def load_suivi() -> dict:
    data = load_json(SUIVI, {}, _suivi_problem)
    data.setdefault("last_visit", None)
    data.setdefault("items", {})
    data.setdefault("skills", {})
    return migrer(data)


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


_MOIS = {"janv": 1, "fevr": 2, "fev": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7, "aout": 8, "sept": 9,
         "oct": 10, "nov": 11, "dec": 12, "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9}


def read_date(text) -> str | None:
    """A date as people and spreadsheets write it -> ISO, or None: 2026-12-20, 2026-12-20T10:00,
    20/12/2026, 20.12.2026, 20-12-2026, 2026/12/20, « 20 décembre 2026 », « 1er déc. 2026 »."""
    t = (text or "").strip() if isinstance(text, str) else ""
    if not t:
        return None
    if re.match(r"\d{4}-\d{2}-\d{2}(?:[T ]|$)", t):
        return parse_date(t[:10])
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", t) or None
    y = mo = d = None
    if m:
        d, mo, y = int(m[1]), int(m[2]), int(m[3])
    elif (m := re.fullmatch(r"(\d{4})[/.](\d{1,2})[/.](\d{1,2})", t)):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    elif (m := re.fullmatch(r"(\d{1,2})(?:er)?\s+([a-z]+)\.?\s+(\d{4})", fold(t))):
        d, y = int(m[1]), int(m[3])
        mo = next((n for k, n in _MOIS.items() if m[2].startswith(k)), None)
    if not (y and mo and d):
        return None
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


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
    data = load_json(FICHES, {}, _dict_of("offres"))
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


@lru_cache(maxsize=8192)
def _words(title: str) -> frozenset[str]:
    return frozenset(w for w in re.findall(r"[a-z0-9+]+", slug(title).replace("-", " ")) if len(w) > 2 and w not in
                     {"stage", "stagiaire", "intern", "internship", "the", "and", "des", "les", "pour", "with", "f/h", "h/f"})


def find_duplicates(items: list[dict]) -> None:
    """The same opportunity seen twice (two job boards, a repost): same structure and a close title, or the same link.
    Indexed by link and by structure, so 300 offers cost 300 readings, not 45 000 comparisons."""
    offers = [i for i in items if i["kind"] == "offre"]
    pairs: list[set[int]] = [set() for _ in offers]
    by_url: dict[str, list[int]] = {}
    by_org: dict[str, list[int]] = {}
    for n, o in enumerate(offers):
        u = (o["url"] or "").split("?")[0].rstrip("/")
        if u:
            by_url.setdefault(u, []).append(n)
        by_org.setdefault(o["orgKey"], []).append(n)
    for group in by_url.values():
        for a in group:
            pairs[a].update(b for b in group if b != a)
    for group in by_org.values():
        words = [_words(offers[n]["title"]) for n in group]
        for i, a in enumerate(group):
            if not words[i]:
                continue
            for j in range(i + 1, len(group)):
                wb = words[j]
                if wb and len(words[i] & wb) / len(words[i] | wb) >= 0.8:
                    pairs[a].add(group[j])
                    pairs[group[j]].add(a)
    for n, o in enumerate(offers):
        o["doublons"] = [offers[m]["id"] for m in sorted(pairs[n])]


_ALSO = re.compile(r"Aussi publiée sur ([^()]+?) \((\d{4}-\d{2}-\d{2})\)")
REPOST_DAYS = 21


@lru_cache(maxsize=4096)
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


ITEM_PROBLEMES: list[dict] = []     # what the last build_items found (ids, statuts)


def _unique(kind: str, path: Path, rows: list[dict], lines: list[int], found: list[dict]):
    """The rows of a file, a second row with the same card id left out (and named in found)."""
    first: dict[str, int] = {}
    for r, line in zip(rows, lines):
        rid = row_id(kind, r)
        if rid in first:
            found.append(problem(path.name, "id_double", f"{path.name} : l'identifiant {rid} est utilisé deux fois "
                                 f"(lignes {first[rid]} et {line}). Seule la première ligne est affichée, et Filon ne modifie "
                                 "plus ces lignes tant que le doublon reste : corrige le fichier.", grave=True, ligne=line, id=rid))
            continue
        first[rid] = line
        yield r, line


def build_items(fiches: dict, settings: dict | None = None) -> list[dict]:
    settings = settings or reglages.load()
    rules = reglages.rules(settings)
    items: list[dict] = []
    found: list[dict] = []
    drafts = {p.stem for p in DRAFTS.glob("*.md")} if DRAFTS.exists() else set()
    header, offres, lines = read_table(OFFRES)
    if offres and "id" not in header:
        found.append(problem(OFFRES.name, "colonne_absente", f"{OFFRES.name} n'a pas de colonne « id » (en-tête modifié ?) : "
                             "aucune offre ne peut s'afficher. Remets l'en-tête d'origine.", grave=True))
    all_notes: dict[str, str] = {}
    rows_ok = []
    for r, line in zip(offres, lines):
        if (r.get("id") or "").strip().isdigit():
            rows_ok.append((r, line))
        elif "id" in header:
            # the card id goes into HTML attributes and URLs: digits only, like the veille writes them
            found.append(problem(OFFRES.name, "id_invalide", f"{OFFRES.name}, ligne {line} : identifiant « {(r.get('id') or '')[:20]} » "
                                 "absent ou non numérique, offre ignorée.", ligne=line))
    for r, line in _unique("offre", OFFRES, [r for r, _ in rows_ok], [n for _, n in rows_ok], found):
        oid = row_id("offre", r)
        notes = r.get("notes") or ""
        all_notes[oid] = notes
        fiche = fiches.get(oid, {})
        ethics, remarks = split_notes(notes)
        lo, hi = parse_pay(fiche.get("remuneration"), notes)
        deadline_raw = (r.get("date_limite") or "").strip()
        deadline = read_date(deadline_raw)
        offer_text = "\n".join(filter(None, [notes, r.get("duree"), fiche.get("duree"), fiche.get("debut"), fiche.get("niveau")]))
        items.append({
            "id": oid,
            "kind": "offre",
            "title": r.get("intitule") or "",
            "org": r.get("structure") or "",
            "orgKey": org_key(r.get("structure") or ""),
            "place": r.get("lieu") or "",
            "duration": r.get("duree") or "",
            "deadline": deadline,
            "deadlineRaw": None if not deadline_raw or UNKNOWN.match(deadline_raw) else deadline_raw,
            # a date limite written but not understood: shown as text, left out of the urgencies (worth a mark)
            "deadlineIllisible": bool(deadline_raw and not deadline and not UNKNOWN.match(deadline_raw)),
            "url": r.get("url") or "",
            "score": int(r["note"]) if (r.get("note") or "").strip().isdigit() else None,
            "csvStatus": r.get("statut") or "",
            "line": line,
            "project": r.get("projet_a_mettre_en_avant") or "",
            "ethics": ethics,
            "remarks": remarks,
            "payMin": lo, "payMax": hi, "pay": pay_label(lo, hi),
            "flags": flags("\n".join([offer_text, *fiche.get("bloquants", [])]), offer_text, hi, ethics, rules),
            "negociable": bool(reglages.NEGOTIABLE.search(offer_text)),
            "ville": reglages.place_of(fiche.get("lieu") or r.get("lieu") or "", settings),
            "seen": read_date(r.get("date_vue")) or r.get("date_vue") or "",
            "type": "",
        })
    _, contacts, clines = read_table(CONTACTS)
    for r, line in _unique("contact", CONTACTS, contacts, clines, found):
        prio = (r.get("priorite") or "").strip()
        items.append({
            "id": row_id("contact", r),
            "kind": "contact",
            "title": r.get("nom") or "",
            "org": r.get("affiliation") or "",
            "orgKey": org_key(r.get("affiliation") or ""),
            "place": r.get("lieu") or "",
            "paper": r.get("article_recent") or "",
            "hook": r.get("accroche") or "",
            "url": r.get("page_publique") or "",
            "priority": int(prio) if prio.isdigit() else None,
            "csvStatus": r.get("statut") or "",
            "line": line,
            "contactDate": r.get("date_contact") or "",
            "remarks": r.get("notes") or "",
            "seen": read_date(r.get("date_vue")) or r.get("date_vue") or "",
            "type": contact_type(r.get("affiliation") or ""),
        })
    for it in items:
        known = known_status(it["csvStatus"])
        it["status"] = known or UNKNOWN_STATUS
        # a statut the app cannot read is kept as it is in the file, and said on the card
        it["statutInconnu"] = None if known else it["csvStatus"]
        if not known:
            found.append(problem(OFFRES.name if it["kind"] == "offre" else CONTACTS.name, "statut_inconnu",
                                 f"{it['id']} : statut « {it['csvStatus'][:60]} » non reconnu, la carte est rangée dans « À faire ». "
                                 "Déplace-la dans la bonne colonne pour corriger le fichier.", ligne=it["line"], id=it["id"]))
        it["hasDraft"] = it["id"] in drafts
    find_duplicates(items)
    reposts(items, all_notes)
    ITEM_PROBLEMES[:] = found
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
    write_text_atomic(ANNONCES / f"{item_id}.txt", text.strip() + "\n")


def watch_state() -> dict:
    data = entreprises.load()
    return {**data, "suivies": entreprises.followed(data), "sites": entreprises.ATS_LABEL}


def docs() -> dict:
    """{"kit": {"o-17": "2026-12-11T09:12:03"}, "entretien": {...}}: documents the veille has written, and when."""
    return {kind: {p.stem: datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds") for p in folder.glob("*.md")}
            if folder.exists() else {} for kind, folder in DOC_DIRS.items()}


def items_now(settings: dict, suivi: dict, fiches: dict | None = None) -> list[dict]:
    items = apply_answers(build_items(load_fiches() if fiches is None else fiches, settings), suivi, settings)
    for it in items:
        if it["statutInconnu"] and suivi["items"].get(it["id"], {}).get("closeReason"):
            it["status"] = "clos"          # closed in the app before the label was changed by hand
    return items


def data_errors() -> list[dict]:
    """Everything wrong found in the data files at their last reading, the serious ones first.
    Each: {"fichier", "code", "grave", "message", and maybe "ligne", "id", "copie"}."""
    out = list(affinite.ILLISIBLES.values())
    for found in CSV_PROBLEMES.values():
        out += found
    out += ITEM_PROBLEMES
    if sauvegarde.ERREUR:
        out.append(sauvegarde.ERREUR)
    return sorted(out, key=lambda p: not p.get("grave"))


def board_state() -> dict:
    """What a swipe changes, without the heavy parts of state()."""
    gouts, settings, suivi = affinite.load_gouts(), reglages.load(), load_suivi()
    items = items_now(settings, suivi)
    return {"gouts": gouts, "affinity": affinite.compute(gouts), "items": items, "suivi": suivi, "dataErrors": data_errors()}


def _list_of(key: str):
    return lambda d: None if isinstance(d.get(key, []), list) else f"« {key} » n'est pas une liste"


def _dict_of(key: str):
    return lambda d: None if isinstance(d.get(key, {}), dict) else f"« {key} » n'est pas un objet"


def state() -> dict:
    gouts, tags, fiches, settings, suivi = affinite.load_gouts(), affinite.load_tags(), load_fiches(), reglages.load(), load_suivi()
    items = items_now(settings, suivi, fiches)
    online = load_json(EN_LIGNE, {"offres": {}}, _dict_of("offres"))
    veille = load_json(JOURNAL, {"passages": []}, _list_of("passages"))
    watch = watch_state()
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
        "online": online,
        "docs": docs(),
        "annonces": annonces(),
        "banque": banque.build(suivi, items, DOC_DIRS["entretien"]),
        "entreprises": watch,
        "reglages": settings,
        "periode": reglages.period_label(settings),
        "cv": cv.info(),
        "veille": veille,
        "dataDir": str(DATA),
        "dataErrors": data_errors(),
    }


# ---------- writes ----------

def set_csv_status(item_id: str, status: str, reason: str | None) -> None:
    """Exactly one row changes, or none and Conflit. A file without a « statut » column gets one."""
    kind, path = ("offre", OFFRES) if item_id.startswith("o-") else ("contact", CONTACTS)
    header, rows = read_csv(path)
    r = one_row(kind, rows, item_id, path)
    if r is None:
        raise Conflit(f"{item_id} n'est plus dans {path.name} (modifié par la veille ?) : recharge la page.")
    r["statut"] = csv_label(status, kind, reason)
    if kind == "contact" and status == "envoye" and not (r.get("date_contact") or "").strip():
        r["date_contact"] = date.today().isoformat()
    for col in ("statut", "date_contact"):
        if col in r and col not in header:
            header.append(col)
    write_csv(path, header, rows)


def apply_status(entry: dict, item_id: str, status: str, reason: str | None) -> None:
    """The one way to move a card: suivi entry and CSV together."""
    entry["closeReason"] = reason if status == "clos" else None
    set_csv_status(item_id, status, reason)


def current_status(item_id: str) -> str | None:
    """The card's column from its CSV row; None if there is no such row; Conflit if there are several."""
    kind, path = ("offre", OFFRES) if item_id.startswith("o-") else ("contact", CONTACTS)
    row = one_row(kind, read_csv(path)[1], item_id, path)
    return status_of(row.get("statut") or "") if row else None


def offer_duplicates(item_id: str) -> list[str]:
    """The cards an offer is a duplicate of (same reading as the board, from offres.csv only)."""
    offers = [{"id": row_id("offre", r), "kind": "offre", "title": r.get("intitule") or "", "url": r.get("url") or "",
               "orgKey": org_key(r.get("structure") or "")} for r in read_csv(OFFRES)[1]]
    find_duplicates(offers)
    return next((o["doublons"] for o in offers if o["id"] == item_id), [])


def stamp() -> str:
    """The « maj » of a suivi entry: when it was last written (to detect two windows writing the same card)."""
    return datetime.now().isoformat(timespec="microseconds")


def remove_entry(entries: list, which) -> None:
    """historyRemove / journalRemove: an index (as before), or the entry itself ({"date", "text"} or the
    journal fields): then the last entry equal on those keys goes, whatever was added since."""
    if isinstance(which, bool):
        return
    if isinstance(which, int):
        if 0 <= which < len(entries):
            entries.pop(which)
        return
    if isinstance(which, dict) and which:
        for n in range(len(entries) - 1, -1, -1):
            if isinstance(entries[n], dict) and all(entries[n].get(k) == v for k, v in which.items()):
                entries.pop(n)
                return


def item_patch_error(item_id: str, body: dict) -> str | None:
    """Why a card update is refused, or None. Checked before anything is written."""
    if "status" in body:
        if body["status"] not in STATUSES:
            return "statut inconnu"
        if current_status(item_id) is None:
            return "fiche introuvable"
    c = body.get("coches")
    if "coches" in body and not (isinstance(c, dict) and all(
            k in COCHE_KEYS and isinstance(v, list) and all(isinstance(x, str) for x in v) for k, v in c.items())):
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
    if "maj" in body and body["maj"] is not None and not isinstance(body["maj"], str):
        return "maj invalide"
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
    if "id" not in header:
        return None, "offres.csv n'a pas de colonne « id » : remets l'en-tête d'origine avant d'ajouter une offre"
    new = max([int(r["id"]) for r in rows if (r.get("id") or "").strip().isdigit()] + [0]) + 1
    limit = txt("date_limite", 60)
    limit = read_date(limit) or limit
    pay = txt("remuneration", 120)
    origin = ORIGINS.get(body.get("origine"), ORIGINS[None])
    notes = " ".join(x for x in (f"Rémunération : {pay}." if pay else "", txt("notes", 2000), origin) if x)
    rows.append({"id": str(new), "date_vue": date.today().isoformat(), "structure": org, "intitule": title,
                 "lieu": txt("lieu", 120), "duree": txt("duree", 120), "date_limite": limit, "url": url,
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


# Filon's window (fenetre.py) puts here what shows an ad sent by the « + Filon » bookmark; None without it
WINDOW_CAPTURE = None
MAX_BODY = 2_000_000            # a JSON request; the CV file has its own limit (cv.MAX_BYTES)
MAX_TEXT = 200_000              # a draft, the profile, a CV text, an ad

# route -> the data files it rewrites: refused at once (409) if one of them is unreadable
WRITES = {
    "/api/visit": [SUIVI], "/api/item/": [SUIVI], "/api/swipe/": [SUIVI, GOUTS], "/api/skill": [SUIVI],
    "/api/reglages": [REGLAGES, SUIVI], "/api/offre": [entreprises.ENTREPRISES], "/api/banque": [SUIVI],
    "/api/entreprises": [entreprises.ENTREPRISES], "/api/entreprises/verifier": [entreprises.ENTREPRISES],
}
_LOADERS = {SUIVI: load_suivi, GOUTS: affinite.load_gouts, REGLAGES: reglages.load, entreprises.ENTREPRISES: entreprises.load}


def check_writable(paths: list[Path]) -> None:
    """Read each file again (a fixed file is writable again), FichierIllisible if one is still unreadable."""
    for p in paths:
        _LOADERS[p]()
        affinite.writable(p)


def opener_command() -> str:
    """The program that opens a file with the desktop's default application."""
    if sys.platform == "darwin":
        return "open"
    if shutil.which("wslview") and "microsoft" in os.uname().release.lower():     # Windows Subsystem for Linux
        return "wslview"
    return "xdg-open"


class RequeteInvalide(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


CSP = ("default-src 'self'; script-src 'self'{hashes}; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'; object-src 'none'")
_INLINE = re.compile(rb"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S)


@lru_cache(maxsize=8)
def _csp(html_digest: bytes, scripts: tuple[bytes, ...]) -> str:
    hashes = "".join(f" 'sha256-{base64.b64encode(hashlib.sha256(x).digest()).decode()}'" for x in scripts)
    return CSP.format(hashes=hashes)


def csp_for(body: bytes) -> str:
    """The page's own inline scripts (the theme set before the first paint) are allowed by their hash,
    computed from the file as it is served: editing index.html never breaks the page."""
    scripts = tuple(_INLINE.findall(body))
    return _csp(hashlib.sha256(body).digest(), scripts)


def log_error(where: str) -> None:
    print(f"[{datetime.now().isoformat(timespec='seconds')}] erreur sur {where}\n{traceback.format_exc()}", file=sys.stderr, flush=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "Filon/1.0"
    timeout = 30                    # a client that stops sending does not hold a thread forever

    def log_message(self, fmt, *args):  # quiet
        pass

    # --- helpers
    def send(self, body: bytes, ctype: str, code: int = 200) -> None:
        self._sent = True
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", csp_for(body) if ctype.startswith("text/html") else CSP.format(hashes=""))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data, code=200):
        self.send(json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", code)

    def send_text(self, text: str, ctype="text/plain; charset=utf-8", code=200):
        self.send(text.encode("utf-8"), ctype, code)

    def body_length(self, limit: int) -> int:
        raw = (self.headers.get("Content-Length") or "").strip()
        if not raw:
            return 0
        if not raw.isdigit():
            raise RequeteInvalide(400, "longueur de requête invalide")
        n = int(raw)
        if n > limit:
            raise RequeteInvalide(413, f"requête trop lourde ({limit // 1_000_000} Mo au plus)")
        return n

    def read_body(self) -> dict:
        n = self.body_length(MAX_BODY)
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

    def guarded(self, run) -> None:
        """Every request ends with an answer: a known refusal (409, 413, 503) or a JSON 500 whose message
        says what broke, the trace going to the server's log. Never a connection closed without a word."""
        self._sent = False
        try:
            run()
        except FichierIllisible as e:
            self.fail(409, {"error": str(e), "illisible": e.probleme["fichier"], "dataErrors": self.safe_errors()})
        except Conflit as e:
            self.fail(409, {"error": str(e), **e.extra})
        except VerrouOccupe as e:
            self.fail(503, {"error": str(e), "occupe": True})
        except RequeteInvalide as e:
            self.fail(e.code, {"error": str(e)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: BLE001  (the point: whatever it is, answer and log it)
            log_error(f"{self.command} {self.path}")
            self.fail(500, {"error": f"erreur interne : {type(e).__name__} : {e}", "interne": True})

    def safe_errors(self) -> list[dict]:
        try:
            return data_errors()
        except Exception:  # noqa: BLE001
            return []

    def fail(self, code: int, body: dict) -> None:
        if self._sent:              # the answer had started: the trace is logged, nothing more to say
            return
        try:
            self.send_json(body, code)
        except OSError:
            pass

    # --- GET
    def do_GET(self):
        self.guarded(self.get)

    def get(self):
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
        self.guarded(self.post)

    def post(self):
        if not self.local_host() or not self.same_origin():
            return self.send_json({"error": "origine refusée"}, 403)
        path = unquote(urlparse(self.path).path)
        if path == "/api/cv":             # a file, not JSON
            return self.post_cv_file()
        try:
            body = self.read_body()
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
            return self.send_json({"error": "JSON invalide"}, 400)
        if path == "/api/vers-fenetre":   # the bookmark's ad, to the open window (nothing is written)
            raw = body.get("capture")
            if not isinstance(raw, str) or len(raw) > MAX_BODY:
                return self.send_json({"error": "capture invalide"}, 400)
            shown = WINDOW_CAPTURE is not None and bool(WINDOW_CAPTURE(raw))
            return self.send_json({"fenetre": shown})
        if path == "/api/verifier":       # slow (network): outside the data lock
            return self.post_verifier()
        if path == "/api/entreprises/verifier":
            check_writable(WRITES[path])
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
                with DATA_LOCK:                 # the app's threads and the veille's scripts, one at a time
                    sauvegarde.daily()      # a copy of the data before the first change of the day
                    check_writable(WRITES.get(prefix, []))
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
        if "maj" in body and (body["maj"] or None) != (entry.get("maj") or None):
            raise Conflit("Cette fiche a été modifiée ailleurs entre-temps (une autre fenêtre de Filon ?). "
                          "Ton changement n'est pas enregistré : la fiche est rechargée, refais-le.",
                          conflit=item_id, entry=entry)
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
            remove_entry(entry.get("journal", []), body["journalRemove"])
        add = body.get("historyAdd")
        if add:
            entry.setdefault("history", []).append({"date": add["date"], "text": add["text"]})
        if "historyRemove" in body:
            remove_entry(entry.get("history", []), body["historyRemove"])
        entry["maj"] = stamp()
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
                entry["maj"] = stamp()
                write_json(SUIVI, suivi)
        elif "choice" in body:
            choice = body["choice"]
            if choice not in affinite.CHOICES or item_id in swipes:
                return self.send_json({"error": "choix refusé"}, 400)
            current = current_status(item_id)
            if current is None:
                return self.send_json({"error": "offre introuvable"}, 404)
            rec = {"choice": choice, "reasons": [], "date": today, "explore": bool(body.get("explore"))}
            if choice == "non" and offer_duplicates(item_id):
                rec["doublon"] = True       # turned down as a duplicate: nothing learnt about tastes
            if isinstance(body.get("reasons"), list):      # the reasons may come with the choice, in one request
                rec["reasons"] = [r for r in body["reasons"] if r in affinite.REASONS]
            if isinstance(body.get("note"), str) and " ".join(body["note"].split()):
                rec["note"] = " ".join(body["note"].split())[:300]
            if choice == "non" and current == "nouveau":
                rec["closed"] = True
                apply_status(entry, item_id, "clos", "écartée")
                entry.setdefault("history", []).append({"date": today, "text": "Écartée au tri", "auto": "tri"})
                entry["maj"] = stamp()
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
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            return self.send_json({"error": "brouillon invalide"}, 400)
        write_text_atomic(p, text)
        return self.send_json({"ok": True, "controle": check_document(text, "brouillon", item_id) if text.strip() else None})

    def post_profil(self, _, body):
        text = body.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            return self.send_json({"error": "profil vide ou trop long"}, 400)
        write_text_atomic(PROFIL, text)
        return self.send_json({"ok": True})

    def post_open(self, _, body):
        p = resolve_piece(str(body.get("path", "")), reglages.load())
        if p is None:
            return self.send_json({"error": "fichier refusé"}, 400)
        opener = opener_command()
        try:
            subprocess.Popen([opener, str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            return self.send_json({"error": f"impossible d'ouvrir le fichier ({e.strerror or e}) : {opener} est-il installé ?"}, 500)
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
        before = reglages.load()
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
                # what the veille or the person added to the old profile is kept (priorities, contacts, signature…)
                text = reglages.merge_profil(PROFIL.read_text(encoding="utf-8"), before, settings, cv.info())
            else:
                text = reglages.profil_markdown(settings, cv.info())
            write_text_atomic(PROFIL, text)
            wrote = True
        return self.send_json({"reglages": settings, "periode": reglages.period_label(settings), "profilEcrit": wrote,
                               "skills": load_suivi()["skills"]})

    def post_cv_file(self):
        if not self.local_host() or not self.same_origin():
            return self.send_json({"error": "origine refusée"}, 403)
        n = self.body_length(cv.MAX_BYTES)
        if not n:
            return self.send_json({"error": "fichier vide ou trop lourd (15 Mo au plus)"}, 400)
        name = unquote(self.headers.get("X-Filename") or "cv")
        data = self.rfile.read(n)
        with DATA_LOCK:
            sauvegarde.daily()
            info, error = cv.save_upload(name, data)
        if error:
            return self.send_json({"error": error}, 400)
        return self.send_json({**info, "texte": cv.text(), "competences": cv.skills_in(cv.text(), CANON)})

    def post_cv_text(self, _, body):
        text = body.get("texte")
        if not isinstance(text, str) or len(text) > MAX_TEXT:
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
                                                "Workable, SmartRecruiters, Recruitee, Teamtailor, Welcome Kit ou Workday"}, 400)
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
            entreprises.run(lock=DATA_LOCK)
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
