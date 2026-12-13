#!/usr/bin/env python3
"""Suit des entreprises par les API publiques de leurs sites carrière, sans IA.

Ashby, Greenhouse, Lever, Workable et SmartRecruiters publient la liste de leurs offres en JSON.
Filon la lit, garde ce qui ressemble à ce qui est cherché (type de poste d'après les réglages, lieux)
et le note dans entreprises.json. Rien ne part dans la recherche : on lit une liste publique.

Les entreprises suivies sont celles ajoutées dans l'app, plus celles de sources.md dont la ligne
donne une adresse de l'un de ces sites (« page carrière » ou « Adresse lue »).

entreprises.json :
  {"entreprises": [{"nom": "Quillon Labs", "ats": "ashby", "slug": "quillon", "ajoutee_le": "2026-12-01"}],
   "verifie_le": "2026-12-11T09:02:11",
   "resultats": {"ashby:quillon": {"offres": 12, "retenues": 2, "erreur": null}},
   "trouvees": {"<url>": {"titre", "entreprise", "cle", "lieu", "contrat", "publiee", "vue_le", "etat": "nouvelle" | "ignoree" | "ajoutee"}}}

  python3 app/entreprises.py           vérifie et affiche les nouvelles offres repérées
  python3 app/entreprises.py --json    même chose, en JSON (la veille s'en sert)
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from affinite import load_json, write_json  # noqa: E402
from chemins import ENTREPRISES, OFFRES, SOURCES  # noqa: E402

# site -> (patterns that give the company's slug, API that lists its offers)
ATS = {
    "ashby": ([r"jobs\.ashbyhq\.com/([\w.-]+)", r"api\.ashbyhq\.com/posting-api/job-board/([\w.-]+)"],
              "https://api.ashbyhq.com/posting-api/job-board/{}"),
    "greenhouse": ([r"(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/([\w.-]+)", r"boards-api\.greenhouse\.io/v1/boards/([\w.-]+)"],
                   "https://boards-api.greenhouse.io/v1/boards/{}/jobs"),
    "lever": ([r"jobs\.(?:eu\.)?lever\.co/([\w.-]+)", r"api\.(?:eu\.)?lever\.co/v0/postings/([\w.-]+)"],
              "https://api.lever.co/v0/postings/{}?mode=json"),
    "workable": ([r"apply\.workable\.com/api/v1/widget/accounts/([\w.-]+)", r"apply\.workable\.com/(?!j/|api/)([\w.-]+)"],
                 "https://apply.workable.com/api/v1/widget/accounts/{}"),
    "smartrecruiters": ([r"api\.smartrecruiters\.com/v1/companies/([\w.-]+)", r"(?:careers|jobs)\.smartrecruiters\.com/([\w.-]+)"],
                        "https://api.smartrecruiters.com/v1/companies/{}/postings?limit=100"),
}
ATS_LABEL = {"ashby": "Ashby", "greenhouse": "Greenhouse", "lever": "Lever", "workable": "Workable", "smartrecruiters": "SmartRecruiters"}
KIND_WORDS = {
    "stage": r"\b(stag(e|iaire)s?|intern(ship)?s?|praktikum|summer (student|analyst))\b",
    "alternance": r"\b(alternan(ce|t)e?s?|apprenti(e|ssage)?s?|work[- ]study|apprentice(ship)?)\b",
}
SENIOR = r"\b(senior|lead|principal|staff|head|director|directeur|directrice|manager|vp)\b"


def detect(url: str) -> tuple[str, str] | None:
    """(site, slug) for a career page or API address of a supported site, else None."""
    for ats, (patterns, _) in ATS.items():
        for pat in patterns:
            m = re.search(pat, url or "", re.I)
            if m and m[1].lower() not in {"api", "v1", "jobs", "j"}:
                return ats, m[1]
    return None


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", (text or "").casefold()) if not unicodedata.combining(c))


def parse(ats: str, data) -> list[dict]:
    """The offers of one board, in one shape: titre, url, lieu, contrat, publiee."""
    out = []
    if ats == "ashby":
        for j in data.get("jobs", []):
            if j.get("isListed") is False:
                continue
            out.append({"titre": j.get("title"), "url": j.get("jobUrl"), "lieu": j.get("location") or "",
                        "contrat": j.get("employmentType") or "", "publiee": (j.get("publishedAt") or "")[:10],
                        "distance": bool(j.get("isRemote"))})
    elif ats == "greenhouse":
        for j in data.get("jobs", []):
            out.append({"titre": j.get("title"), "url": j.get("absolute_url"), "lieu": (j.get("location") or {}).get("name", ""),
                        "contrat": "", "publiee": (j.get("updated_at") or "")[:10], "distance": False})
    elif ats == "lever":
        for j in data if isinstance(data, list) else []:
            c = j.get("categories") or {}
            out.append({"titre": j.get("text"), "url": j.get("hostedUrl"), "lieu": c.get("location") or "",
                        "contrat": c.get("commitment") or "", "distance": j.get("workplaceType") == "remote",
                        "publiee": datetime.fromtimestamp(j["createdAt"] / 1000).date().isoformat() if j.get("createdAt") else ""})
    elif ats == "workable":
        for j in data.get("jobs", []):
            out.append({"titre": j.get("title"), "url": j.get("url") or j.get("shortlink"),
                        "lieu": ", ".join(filter(None, [j.get("city"), j.get("country")])), "contrat": j.get("employment_type") or "",
                        "publiee": j.get("published_on") or "", "distance": bool(j.get("telecommuting"))})
    elif ats == "smartrecruiters":
        for j in data.get("content", []):
            loc = j.get("location") or {}
            company = (j.get("company") or {}).get("identifier", "")
            out.append({"titre": j.get("name"), "url": f"https://jobs.smartrecruiters.com/{company}/{j.get('id')}",
                        "lieu": loc.get("fullLocation") or loc.get("city") or "",
                        "contrat": " ".join(filter(None, [(j.get("typeOfEmployment") or {}).get("label"), (j.get("experienceLevel") or {}).get("label")])),
                        "publiee": (j.get("releasedDate") or "")[:10], "distance": bool(loc.get("remote"))})
    return [o for o in out if o["titre"] and o["url"]]


def wanted(offer: dict, settings: dict) -> bool:
    """Close to what is searched: the kind of post (title or contract), and a place among the wanted ones."""
    text = f"{offer['titre']} {offer['contrat']}"
    kind = settings.get("recherche") or "stage"
    if kind in KIND_WORDS:
        if not re.search(KIND_WORDS[kind], text, re.I):
            return False
    elif re.search("|".join([*KIND_WORDS.values(), SENIOR]), text, re.I):
        return False                  # a first job: not an internship, not a senior post
    if settings.get("etranger"):
        return True
    place = _plain(offer["lieu"])
    if not place:
        return True                   # unknown: shown, the person decides
    if offer.get("distance") and settings.get("teletravail"):
        return True
    cities = [_plain(c) for c in settings.get("lieux") or []]
    return not cities or any(c and c in place for c in cities)


def from_sources() -> list[dict]:
    """Companies of sources.md whose line has an address of a supported site."""
    if not SOURCES.exists():
        return []
    out = []
    for line in SOURCES.read_text(encoding="utf-8").splitlines():
        for url in re.findall(r"https?://[^\s)>\]]+", line):
            found = detect(url)
            if found:
                name = re.sub(r"^\s*[-*]\s*", "", re.split(r"\s+[—–-]\s+", line)[0]).strip() or found[1]
                out.append({"nom": name[:80], "ats": found[0], "slug": found[1], "source": "sources.md"})
                break
    return out


def load() -> dict:
    data = load_json(ENTREPRISES, {})
    data = data if isinstance(data, dict) else {}
    data.setdefault("entreprises", [])
    data.setdefault("trouvees", {})
    data.setdefault("resultats", {})
    return data


def followed(data: dict) -> list[dict]:
    """Added in the app first, then sources.md, one entry per board."""
    seen, out = set(), []
    for c in [*({**c, "source": "app"} for c in data["entreprises"]), *from_sources()]:
        k = f"{c['ats']}:{c['slug'].lower()}"
        if k not in seen:
            seen.add(k)
            out.append({**c, "cle": k})
    return out


def norm_url(url: str) -> str:
    return (url or "").split("?")[0].split("#")[0].rstrip("/").lower()


def known_urls() -> set[str]:
    from server import read_csv
    return {norm_url(r.get("url", "")) for r in read_csv(OFFRES)[1] if r.get("url")}


def run(fetch=None, settings: dict | None = None, lock=None) -> dict:
    """Read every followed board, note the new matching offers. fetch(url) -> (status, body) for tests.
    lock: held while the file is read again and written (the app may change it during the reading)."""
    import contextlib

    import reglages
    if fetch is None:
        from verifier import fetch as _fetch
        fetch = lambda u: _fetch(u, limit=50_000_000)  # noqa: E731
    settings = settings or reglages.load()
    data = load()
    companies = followed(data)

    def read(c: dict) -> tuple[dict, list[dict], str | None]:
        code, body = fetch(ATS[c["ats"]][1].format(c["slug"]))
        if code != 200:
            return c, [], f"HTTP {code}" if code else f"pas de réponse ({body})"
        try:
            return c, parse(c["ats"], json.loads(body)), None
        except (json.JSONDecodeError, AttributeError, TypeError, KeyError):
            return c, [], "réponse illisible"

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(read, companies))
    with lock or contextlib.nullcontext():
        return _merge(load(), companies, results, settings)


def _merge(data: dict, companies: list[dict], results: list, settings: dict) -> dict:
    known = known_urls()
    today = date.today().isoformat()
    found = data["trouvees"]
    online: set[str] = set()
    data["resultats"] = {}
    for c, offers, error in results:
        keep = [o for o in offers if wanted(o, settings)]
        data["resultats"][c["cle"]] = {"offres": len(offers), "retenues": len(keep), "erreur": error}
        for o in keep:
            online.add(o["url"])
            if norm_url(o["url"]) in known:
                if o["url"] in found:
                    found[o["url"]]["etat"] = "ajoutee"
                continue
            prev = found.get(o["url"], {})
            found[o["url"]] = {"titre": o["titre"], "entreprise": c["nom"], "cle": c["cle"], "lieu": o["lieu"], "contrat": o["contrat"],
                               "publiee": o["publiee"], "vue_le": prev.get("vue_le", today), "etat": prev.get("etat", "nouvelle")}
    failed = {c["cle"] for c, _, error in results if error}
    for url in list(found):
        f = found[url]
        if f["etat"] == "nouvelle" and url not in online and f.get("cle") not in failed:
            del found[url]            # gone from the board before anyone looked: nothing to keep
    data["verifie_le"] = datetime.now().isoformat(timespec="seconds")
    write_json(ENTREPRISES, data)
    return data


def new_offers(data: dict) -> list[dict]:
    return [{"url": u, **f} for u, f in data["trouvees"].items() if f["etat"] == "nouvelle"]


def main(argv: list[str]) -> int:
    data = run()
    fresh = new_offers(data)
    if "--json" in argv:
        print(json.dumps({"verifie_le": data["verifie_le"], "nouvelles": fresh, "resultats": data["resultats"]}, ensure_ascii=False, indent=2))
        return 0
    n = len(data["resultats"])
    errors = [f"{k} : {r['erreur']}" for k, r in data["resultats"].items() if r["erreur"]]
    print(f"{n} entreprise{'s' if n > 1 else ''} suivie{'s' if n > 1 else ''}, {len(fresh)} offre{'s' if len(fresh) > 1 else ''} à regarder.")
    for f in fresh:
        print(f"- {f['entreprise']} · {f['titre']} · {f['lieu'] or 'lieu non indiqué'}\n  {f['url']}")
    for e in errors:
        print(f"! {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
