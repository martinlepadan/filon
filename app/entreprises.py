#!/usr/bin/env python3
"""Suit des entreprises par les listes d'offres publiques de leurs sites carrière, sans IA.

Sites lus : Ashby, Greenhouse, Lever (et son instance européenne), Workable, SmartRecruiters et
Recruitee (JSON), Teamtailor (flux RSS), Welcome Kit (page HTML sans JavaScript) et Workday (API en POST,
filtrée sur le type de poste quand le site le permet). Filon garde ce qui ressemble à ce qui est
cherché (type de poste d'après les réglages, lieux de la zone) et le note dans entreprises.json.
Rien ne part dans la recherche : on lit une liste publique, une requête à la fois par site, sans
nouvel essai après un refus (429) de Workday ou de Workable.

Les entreprises suivies sont celles ajoutées dans l'app, plus celles de sources.md dont la ligne
donne une adresse de l'un de ces sites (page carrière ou « Adresse lue »). Les sections de sources.md
dont le titre dit « exclus », « à vérifier », « à valider » ou « annuaires » ne sont pas lues.

entreprises.json :
  {"entreprises": [{"nom": "Quillon Labs", "ats": "ashby", "slug": "quillon", "ajoutee_le": "2026-12-01"}],
   "verifie_le": "2026-12-11T09:02:11",
   "resultats": {"ashby:quillon": {"offres": 12, "retenues": 2, "erreur": null, "remarque": "…" (s'il y en a une)}},
   "ecartees": [{"titre", "entreprise", "lieu", "url"}]   (le bon type de poste, hors de la zone : à repêcher au besoin)
   "trouvees": {"<url>": {"titre", "entreprise", "cle", "lieu", "contrat", "publiee", "vue_le",
                          "etat": "nouvelle" | "ignoree" | "ecartee" | "ajoutee"}}}
  « nouvelle » : à regarder ; « ignoree » : écartée par la personne dans l'app ; « ecartee » : écartée par
  la veille ; « ajoutee » : présente dans offres.csv. Seules les « nouvelle » sont notifiées.

  python3 app/entreprises.py                       vérifie et affiche les nouvelles offres repérées
  python3 app/entreprises.py --json                même chose, en JSON (la veille s'en sert)
  python3 app/entreprises.py --marquer ecartee <url> [<url>…]   la veille a trié ces offres (ou « ajoutee »)
  python3 app/entreprises.py --synchro             sans réseau : passe en « ajoutee » ce qui est dans offres.csv
  python3 app/entreprises.py --detecter <url> [<url>…]          cherche le site d'offres dans le HTML d'une page carrière
"""

from __future__ import annotations

import html
import json
import re
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from affinite import load_json, write_json  # noqa: E402
from chemins import ENTREPRISES, OFFRES, SOURCES  # noqa: E402
from verrou import verrou  # noqa: E402

# site -> (patterns that give the company's slug, address that lists its offers)
# Workday's slug is « <host>/<site> », for example « acme.wd3/Careers ».
ATS = {
    "ashby": ([r"jobs\.ashbyhq\.com/([\w.-]+)", r"api\.ashbyhq\.com/posting-api/job-board/([\w.-]+)"],
              "https://api.ashbyhq.com/posting-api/job-board/{}"),
    "greenhouse": ([r"(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/([\w.-]+)", r"boards-api\.greenhouse\.io/v1/boards/([\w.-]+)",
                    r"greenhouse\.io/embed/job_board(?:/js)?\?for=([\w.-]+)"],
                   "https://boards-api.greenhouse.io/v1/boards/{}/jobs"),
    "lever_eu": ([r"jobs\.eu\.lever\.co/([\w.-]+)", r"api\.eu\.lever\.co/v0/postings/([\w.-]+)"],
                 "https://api.eu.lever.co/v0/postings/{}?mode=json"),
    "lever": ([r"jobs\.lever\.co/([\w.-]+)", r"api\.lever\.co/v0/postings/([\w.-]+)"],
              "https://api.lever.co/v0/postings/{}?mode=json"),
    "workable": ([r"apply\.workable\.com/api/v1/widget/accounts/([\w.-]+)", r"apply\.workable\.com/(?!j/|api/)([\w.-]+)"],
                 "https://apply.workable.com/api/v1/widget/accounts/{}"),
    "smartrecruiters": ([r"api\.smartrecruiters\.com/v1/companies/([\w.-]+)", r"(?:careers|jobs)\.smartrecruiters\.com/([\w.-]+)"],
                        "https://api.smartrecruiters.com/v1/companies/{}/postings?limit=100"),
    "recruitee": ([r"([\w-]+)\.recruitee\.com"], "https://{}.recruitee.com/api/offers/"),
    "teamtailor": ([r"([\w-]+)\.teamtailor\.com"], "https://{}.teamtailor.com/jobs.rss"),
    "welcomekit": ([r"([\w-]+)\.welcomekit\.co"], "https://{}.welcomekit.co/"),
    "workday": ([r"([\w-]+\.wd\d+)\.myworkdayjobs\.com/(?:wday/cxs/[\w-]+/)?(?:[a-z]{2}-[a-z]{2}/)?([\w-]+)"],
                "https://{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"),
}
ATS_LABEL = {"ashby": "Ashby", "greenhouse": "Greenhouse", "lever": "Lever", "lever_eu": "Lever", "workable": "Workable",
             "smartrecruiters": "SmartRecruiters", "recruitee": "Recruitee", "teamtailor": "Teamtailor",
             "welcomekit": "Welcome Kit", "workday": "Workday"}
NOT_A_SLUG = {"api", "v1", "jobs", "j", "www", "cdn", "static", "assets", "embed", "app", "careers", "widget", "wday", "job"}
TEXT_SITES = {"teamtailor", "welcomekit"}          # the others answer JSON
EMPTY_LOOKS_LIKE_200 = {"smartrecruiters", "welcomekit"}   # an unknown company gets « 200, no offer »
KIND_WORDS = {
    "stage": r"\b(stag(e|iaire)s?|intern(ship)?s?|praktikum|trainee(ship)?s?|working student|werkstudent|student researcher"
             r"|summer (student|analyst))\b",
    "alternance": r"\b(alternan(ce|t)e?s?|apprenti(e|ssage)?s?|work[- ]study|apprentice(ship)?)\b",
}
# Workday filters: the facet values that mean this kind of post
KIND_FACET = {"stage": r"intern|trainee|stagi|\bstage|student|praktik", "alternance": r"apprenti|alternan|work[- ]study"}
KIND_SEARCH = {"stage": "stage", "alternance": "alternance"}     # when a Workday site has no such facet
SENIOR = r"\b(senior|lead|principal|staff|head|director|directeur|directrice|manager|vp)\b"

SPACING = 0.5        # seconds between two requests to the same site
WD_PAGES = 3         # Workday answers 20 offers a page: 60 at most, to stay under its rate limit
WD_SPACING = 1.0
SR_PAGES = 5         # SmartRecruiters answers 100 offers a page: 500 at most

# Places that belong to a wanted place: a city's suburbs, a region's cities. Generic French geography,
# used only to widen the zone of the settings (« lieux »), never to narrow it.
_IDF = ["ile-de-france", "idf", "region parisienne", "grand paris", "paris area", "palaiseau", "saclay", "massy", "orsay",
        "gif-sur-yvette", "les ulis", "courtaboeuf", "saint-denis", "saint-ouen", "la defense", "puteaux", "courbevoie",
        "nanterre", "issy-les-moulineaux", "boulogne-billancourt", "levallois", "levallois-perret", "neuilly-sur-seine",
        "clichy", "montrouge", "chatillon", "malakoff", "vanves", "meudon", "sevres", "bagneux", "arcueil", "gentilly",
        "le kremlin-bicetre", "villejuif", "ivry-sur-seine", "vitry-sur-seine", "montreuil", "vincennes", "pantin",
        "aubervilliers", "bobigny", "noisy-le-grand", "marne-la-vallee", "champs-sur-marne", "creteil", "rungis", "orly",
        "velizy", "velizy-villacoublay", "guyancourt", "versailles", "saint-quentin-en-yvelines", "elancourt", "cergy",
        "evry", "saint-cloud", "rueil-malmaison", "suresnes", "colombes", "gennevilliers", "asnieres-sur-seine",
        "le plessis-robinson", "chatou", "roissy", "hauts-de-seine", "seine-saint-denis", "val-de-marne", "essonne",
        "yvelines", "val-d'oise"]
_RENNES = ["rennes", "cesson-sevigne", "saint-gregoire", "bruz", "chartres-de-bretagne", "thorigne-fouillard", "betton",
           "pace", "le rheu", "chantepie", "vern-sur-seiche", "ille-et-vilaine"]
_BRETAGNE = ["bretagne", "brittany", *_RENNES, "brest", "plouzane", "lannion", "pleumeur-bodou", "quimper", "lorient",
             "ploemeur", "vannes", "saint-malo", "saint-brieuc", "morlaix", "guingamp", "dinan", "fougeres", "vitre",
             "concarneau", "landerneau", "pontivy", "finistere", "morbihan", "cotes-d'armor"]
_MONTPELLIER = ["castelnau-le-lez", "lattes", "perols", "clapiers", "montferrier-sur-lez", "juvignac", "saint-jean-de-vedas",
                "grabels", "jacou", "mauguio", "baillargues", "le cres", "vendargues", "saint-clement-de-riviere", "herault"]
NEAR = {
    "paris": _IDF, "ile-de-france": ["paris", *_IDF], "rennes": _RENNES, "bretagne": _BRETAGNE,
    "montpellier": _MONTPELLIER,
    "lyon": ["villeurbanne", "ecully", "bron", "venissieux", "vaulx-en-velin", "dardilly", "limonest", "rhone"],
    "toulouse": ["blagnac", "colomiers", "labege", "ramonville", "balma", "tournefeuille", "haute-garonne"],
    "bordeaux": ["merignac", "pessac", "talence", "begles", "gironde"],
    "nantes": ["saint-herblain", "reze", "orvault", "carquefou", "loire-atlantique"],
    "lille": ["villeneuve-d'ascq", "roubaix", "tourcoing", "lambersart", "marcq-en-baroeul", "euralille"],
    "grenoble": ["meylan", "montbonnot", "saint-martin-d'heres", "crolles", "echirolles", "inovallee", "isere"],
    "marseille": ["aix-en-provence", "la ciotat", "aubagne", "bouches-du-rhone"],
    "nice": ["sophia antipolis", "sophia-antipolis", "valbonne", "biot", "antibes", "alpes-maritimes"],
    "strasbourg": ["illkirch", "schiltigheim", "bas-rhin"],
}
COUNTRY_WORDS = {"france": "France"}       # a zone in France also takes « France » or « Remote - France » alone
_COUNTRY_TOKENS = {"france": {"france", "fr", "fra"}}
_REMOTE = {"remote", "hybrid", "hybride", "teletravail", "full", "fully", "anywhere"}


def detect(url: str) -> tuple[str, str] | None:
    """(site, slug) for a career page or API address of a supported site, else None."""
    for ats, (patterns, _) in ATS.items():
        for pat in patterns:
            m = re.search(pat, url or "", re.I)
            if not m:
                continue
            if ats == "workday":           # a Workday site is often called « Careers » or « jobs »
                if m[2].lower() != "wday":
                    return ats, f"{m[1].lower()}/{m[2]}"
            elif m[1].lower() not in NOT_A_SLUG:
                return ats, m[1]
    return None


def api_url(ats: str, slug: str) -> str:
    if ats == "workday":
        host, site = slug.split("/", 1)
        return ATS["workday"][1].format(host=host, tenant=host.split(".")[0], site=site)
    return ATS[ats][1].format(slug)


def board_url(ats: str, slug: str) -> str:
    """The address to write in sources.md (« Adresse lue »): the list of offers of that board."""
    if ats == "workday":
        host, site = slug.split("/", 1)
        return f"https://{host}.myworkdayjobs.com/{site}"
    return api_url(ats, slug)


def scan_html(text: str) -> list[tuple[str, str]]:
    """Boards named in the raw HTML of a career page: the iframe, script or link that JavaScript would load."""
    out: list[tuple[str, str]] = []
    for url in re.findall(r"""(?:https?:)?//[^\s"'<>\\)]+""", text or ""):
        found = detect(url)
        if found and all((a, s.lower()) != (found[0], found[1].lower()) for a, s in out):
            out.append(found)
    return out


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", (text or "").casefold()) if not unicodedata.combining(c))


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def _workday_day(posted: str) -> str:
    """« Posted Today », « Posted Yesterday », « Posted 3 Days Ago » -> a date; « 30+ Days Ago » -> unknown."""
    p = (posted or "").lower()
    days = 0 if "today" in p else 1 if "yesterday" in p else None
    m = re.search(r"posted (\d+) days? ago", p)
    if m:
        days = int(m[1])
    return (date.today() - timedelta(days=days)).isoformat() if days is not None else ""


def parse(ats: str, data, slug: str = "") -> list[dict]:
    """The offers of one board, in one shape: titre, url, lieu, contrat, publiee, distance.
    data: the decoded JSON, or the text for Teamtailor (RSS) and Welcome Kit (HTML)."""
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
    elif ats in ("lever", "lever_eu"):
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
    elif ats == "recruitee":
        for j in data.get("offers", []):
            out.append({"titre": j.get("title"), "url": j.get("careers_url"),
                        "lieu": j.get("location") or ", ".join(filter(None, [j.get("city"), j.get("country")])),
                        "contrat": (j.get("employment_type_code") or "").replace("_", " "),
                        "publiee": (j.get("published_at") or "")[:10], "distance": bool(j.get("remote"))})
    elif ats == "teamtailor":
        ns = {"tt": "https://teamtailor.com/locations"}
        if re.search(r"<!(DOCTYPE|ENTITY)", data or "", re.I):
            raise ValueError("RSS with a DOCTYPE: not parsed (entities)")   # a plain feed has none
        for item in ElementTree.fromstring(data).iter("item"):
            places = [", ".join(filter(None, [(loc.findtext("tt:city", "", ns) or "").strip(), (loc.findtext("tt:country", "", ns) or "").strip()]))
                      for loc in item.findall("tt:locations/tt:location", ns)]
            try:
                published = parsedate_to_datetime(item.findtext("pubDate", "")).date().isoformat()
            except (TypeError, ValueError):
                published = ""
            out.append({"titre": (item.findtext("title") or "").strip(), "url": (item.findtext("link") or "").strip(),
                        "lieu": " ; ".join(p for p in places if p), "contrat": "", "publiee": published,
                        "distance": (item.findtext("remoteStatus") or "").strip().lower() in ("fully", "remote")})
    elif ats == "welcomekit":
        base = f"https://{slug}.welcomekit.co"
        for block in re.split(r'<li class="jobs-list-item"', data or "")[1:]:
            href = re.search(r'class="jobs-list-item-link"[^>]*href="([^"]+)"|href="([^"]+)"[^>]*class="jobs-list-item-link"', block)
            title = re.search(r'class="jobs-list-item-title"[^>]*>(.*?)</h3>', block, re.S)
            kind = re.search(r'class="jobs-list-item-contract-type"[^>]*>(.*?)</li>', block, re.S)
            office = re.search(r'class="jobs-list-item-office"[^>]*>(.*?)</li>', block, re.S)
            if not (href and title):
                continue
            link = html.unescape(href[1] or href[2])
            out.append({"titre": _clean(title[1]), "url": link if link.startswith("http") else base + link,
                        "lieu": _clean(office[1]) if office else "", "contrat": _clean(kind[1]) if kind else "",
                        "publiee": "", "distance": False})
    elif ats == "workday":
        host, site = slug.split("/", 1)
        for j in data.get("jobPostings", []):
            path = j.get("externalPath") or ""
            out.append({"titre": j.get("title"), "url": f"https://{host}.myworkdayjobs.com/{site}{path}" if path else "",
                        "lieu": j.get("locationsText") or "", "contrat": data.get("_contrat", ""),
                        "publiee": _workday_day(j.get("postedOn", "")), "distance": False})
    return [o for o in out if o["titre"] and o["url"]]


def _word_in(word: str, place: str) -> bool:
    return bool(word) and re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", place) is not None


def zone(settings: dict) -> tuple[set[str], set[str]]:
    """(places of the zone, country words of the zone), from « lieux »: each place, its suburbs and its region's cities."""
    words, countries = set(), set()
    for lieu in settings.get("lieux") or []:
        p = _plain(lieu).strip()
        if not p:
            continue
        words.add(p)
        near = NEAR.get(p, [])
        words.update(near)
        if p in NEAR or p in COUNTRY_WORDS or any(p in v for v in NEAR.values()):
            countries.add("france")
    return words, countries


def why_not(offer: dict, settings: dict) -> str | None:
    """None when the offer is close to what is searched, else the reason: « type de poste » or « lieu »."""
    text = f"{offer['titre']} {offer['contrat']}"
    kind = settings.get("recherche") or "stage"
    if kind in KIND_WORDS:
        if not re.search(KIND_WORDS[kind], text, re.I):
            return "type de poste"
    elif re.search("|".join([*KIND_WORDS.values(), SENIOR]), text, re.I):
        return "type de poste"           # a first job: not an internship, not a senior post
    if settings.get("etranger"):
        return None
    place = _plain(offer["lieu"])
    if not place.strip() or re.fullmatch(r"\s*\d+\s+(locations?|lieux|sites)\s*", place):
        return None                      # unknown or several places: shown, the person decides
    if offer.get("distance") and settings.get("teletravail"):
        return None
    words, countries = zone(settings)
    if not words:
        return None
    if any(_word_in(w, place) for w in words):
        return None
    # « France », « Remote - France », « Hybrid, FR »: the country of the zone, no city given
    rest = set(re.findall(r"[a-z]+", place))
    for c in countries:
        rest -= _COUNTRY_TOKENS.get(c, set())
    if settings.get("teletravail"):
        rest -= _REMOTE
    if not rest and (countries or settings.get("teletravail")) and re.search(r"[a-z]", place):
        return None
    return "lieu"


def wanted(offer: dict, settings: dict) -> bool:
    """Close to what is searched: the kind of post (title or contract), and a place of the zone."""
    return why_not(offer, settings) is None


_SKIP_SECTION = re.compile(r"exclu|[àa] v[ée]rifier|[àa] valider|annuaire|non lus?\b|pas encore lu", re.I)


def _line_name(line: str) -> str:
    s = line.strip()
    if s.startswith("|"):
        return s.strip("|").split("|")[0].strip()
    s = re.sub(r"\s*\([^)]*\)", "", re.sub(r"^\s*[-*]\s*", "", s))     # « Quillon (ML et assurance) : … »
    return re.split(r"\s+[—–]\s+|\s+:\s+|\s*https?://", s)[0].strip(" :—–-")


def from_sources(text: str | None = None) -> list[dict]:
    """Companies of sources.md whose line has an address of a supported site.
    A line is « - Name : <url> », « - Name — page carrière : <url> — Adresse lue : <url> » or a table row
    « | Name | <page> | <address read> | »: the name is the first cell, the boards are found in every cell."""
    if text is None:
        if not SOURCES.exists():
            return []
        text = SOURCES.read_text(encoding="utf-8")
    out, section = [], ""
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            section = line
            continue
        if _SKIP_SECTION.search(section):
            continue
        boards: list[tuple[str, str]] = []
        for url in re.findall(r"https?://[^\s)>\]|,]+", line):
            found = detect(url)
            if found and all((a, s.lower()) != (found[0], found[1].lower()) for a, s in boards):
                boards.append(found)
        if not boards:
            continue
        name = _line_name(line)
        names = [n.strip() for n in re.split(r",\s*|\s+et\s+", name)] if len(boards) > 1 else [name]
        for i, (ats, slug) in enumerate(boards):
            nom = names[i] if len(names) == len(boards) else (name if i == 0 else slug)
            out.append({"nom": (nom or slug)[:80], "ats": ats, "slug": slug, "source": "sources.md"})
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


def default_fetch(url: str, payload: dict | None = None) -> tuple[int, str]:
    """GET, or POST of a JSON body. No new try after a 429 from Workday or Workable: asking again makes it worse."""
    from verifier import RETRIES, fetch
    host = urlsplit(url).netloc
    retries = 0 if ("myworkdayjobs.com" in host or "workable.com" in host) else RETRIES
    return fetch(url, limit=50_000_000, data=payload, retries=retries,
                 accept="application/json, application/rss+xml, text/html;q=0.9, */*;q=0.8")


def _http_error(code: int, body: str) -> str:
    if code == 429:
        return "HTTP 429 : le site limite les requêtes, pas de nouvel essai pendant ce passage"
    return f"HTTP {code}" if code else f"pas de réponse ({body})"


def _facets(facets: list, test) -> dict[str, list[tuple[str, str]]]:
    """{facetParameter: [(id, descriptor)]} of the facet values that pass test, nested groups included."""
    out: dict[str, list[tuple[str, str]]] = {}
    for f in facets or []:
        param = f.get("facetParameter") or ""
        for v in f.get("values") or []:
            if v.get("values"):
                for k, vals in _facets([v], test).items():
                    out.setdefault(k, []).extend(vals)
            elif v.get("id") and test(param, v.get("descriptor") or ""):
                out.setdefault(param, []).append((v["id"], v.get("descriptor") or ""))
    return out


def read_workday(slug: str, fetch, settings: dict) -> tuple[list[dict], str | None, str | None]:
    """One board of Workday: a first request for its filters, then at most WD_PAGES pages of the kind of post
    wanted, in the country of the zone. A 429 stops the reading: what was read is kept, with a remark."""
    url = api_url("workday", slug)
    code, body = fetch(url, {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""})
    if code != 200:
        return [], _http_error(code, body), None
    first = json.loads(body)
    kind = settings.get("recherche") or "stage"
    pattern = KIND_FACET.get(kind)
    kinds = _facets(first.get("facets"), lambda p, d: bool(pattern) and not re.search(r"locat|date|countr", p, re.I)
                    and re.search(pattern, d, re.I) is not None)
    best = max(kinds.items(), key=lambda kv: len(kv[1]), default=None)
    applied: dict[str, list[str]] = {}
    contrat, search = "", ""
    if best:
        applied[best[0]] = [i for i, _ in best[1]]
        contrat = " / ".join(d for _, d in best[1])
    else:
        search = KIND_SEARCH.get(kind, "")
    if not settings.get("etranger"):
        names = {COUNTRY_WORDS[c].lower() for c in zone(settings)[1]}
        country = _facets(first.get("facets"), lambda p, d: "countr" in p.lower() and d.lower() in names)
        applied.update({k: [i for i, _ in v] for k, v in country.items()})
    offers: list[dict] = []
    total, remark = None, None
    for page in range(WD_PAGES):
        if not applied and not search and page == 0:
            data = first
        else:
            time.sleep(WD_SPACING)
            code, body = fetch(url, {"appliedFacets": applied, "limit": 20, "offset": 20 * page, "searchText": search})
            if code != 200:
                if code == 429:
                    remark = "lecture partielle : le site limite les requêtes (429)"
                if not offers and code != 429:
                    return [], _http_error(code, body), None
                break
            data = json.loads(body)
        if total is None:
            total = data.get("total") or 0
        page_offers = parse("workday", {**data, "_contrat": contrat}, slug)
        offers += page_offers
        if len(data.get("jobPostings") or []) < 20 or len(offers) >= total:
            break
    if total and total > len(offers) and not remark:
        remark = f"{total} offres de ce type, {len(offers)} lues (les plus récentes)"
    if not best and kind in KIND_FACET:
        remark = " ; ".join(filter(None, [remark, f"pas de filtre « {kind} » sur ce site : recherche du mot « {search} »"]))
    return offers, None, remark


def _smartrecruiters_pages(slug: str, first: dict, fetch) -> tuple[dict, str | None]:
    """SmartRecruiters answers 100 offers a page: the next pages, up to SR_PAGES. A page that fails ends
    the reading, what was read is kept, with a remark."""
    content = list(first.get("content") or [])
    total = first.get("totalFound") or 0
    for page in range(1, SR_PAGES):
        if len(content) >= total:
            break
        time.sleep(SPACING)
        code, body = fetch(f"{api_url('smartrecruiters', slug)}&offset={100 * page}")
        more = []
        if code == 200:
            try:
                more = json.loads(body).get("content") or []
            except (json.JSONDecodeError, AttributeError):
                pass
        if not more:
            break
        content += more
    remark = f"{total} offres en ligne, {len(content)} lues" if total > len(content) else None
    return {**first, "content": content}, remark


def read(c: dict, fetch, settings: dict) -> tuple[list[dict], str | None, str | None]:
    """(offers, error, remark) for one followed company."""
    try:
        if c["ats"] == "workday":
            return read_workday(c["slug"], fetch, settings)
        code, body = fetch(api_url(c["ats"], c["slug"]))
        if code != 200:
            return [], _http_error(code, body), None
        data = body if c["ats"] in TEXT_SITES else json.loads(body)
        remark = None
        if c["ats"] == "smartrecruiters":
            data, remark = _smartrecruiters_pages(c["slug"], data, fetch)
        return parse(c["ats"], data, c["slug"]), None, remark
    except (json.JSONDecodeError, ElementTree.ParseError, AttributeError, TypeError, KeyError, ValueError):
        return [], "réponse illisible", None


def _group(c: dict) -> str:
    """Boards read one after the other: same site (or same Workday host)."""
    return f"workday:{c['slug'].split('/')[0]}" if c["ats"] == "workday" else c["ats"].replace("_eu", "")


def read_all(companies: list[dict], fetch, settings: dict) -> list[tuple]:
    """Sites in parallel, one request at a time on each. After a 404 or a 429, Workable throttles every
    address of the machine: the other Workable boards are not read during this run."""
    groups: dict[str, list[int]] = {}
    for i, c in enumerate(companies):
        groups.setdefault(_group(c), []).append(i)
    results: list[tuple] = [()] * len(companies)

    def one_site(indexes: list[int]) -> None:
        blocked = None
        for n, i in enumerate(indexes):
            c = companies[i]
            if blocked:
                results[i] = (c, [], blocked, None)
                continue
            if n:
                time.sleep(SPACING)
            offers, error, remark = read(c, fetch, settings)
            results[i] = (c, offers, error, remark)
            if c["ats"] == "workable" and error and ("404" in error or "429" in error):
                blocked = f"non lu : Workable bloque les lectures après une adresse fausse ({c['slug']} : {error[:8]})"

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(one_site, groups.values()))
    return results


def run(fetch=None, settings: dict | None = None, lock=None) -> dict:
    """Read every followed board, note the new matching offers. fetch(url[, json_body]) -> (status, body) for tests.
    lock: held while the file is read again and written (the app may change it during the reading);
    by default the file lock shared with the app (verrou.py)."""
    import reglages
    settings = settings or reglages.load()
    data = load()
    companies = followed(data)
    results = read_all(companies, fetch or default_fetch, settings)
    with lock or verrou():
        return _merge(load(), companies, results, settings)


def mark_added(data: dict, known: set[str] | None = None) -> int:
    """Found offers that are now in offres.csv become « ajoutee »: they are never notified again."""
    known = known_urls() if known is None else known
    n = 0
    for url, f in data["trouvees"].items():
        if f.get("etat") in ("nouvelle", "ecartee", "ignoree") and norm_url(url) in known:
            f["etat"] = "ajoutee"
            n += 1
    return n


def _merge(data: dict, companies: list[dict], results: list, settings: dict) -> dict:
    known = known_urls()
    today = date.today().isoformat()
    found = data["trouvees"]
    previous = data.get("resultats") or {}
    online: set[str] = set()
    data["resultats"], data["ecartees"] = {}, []
    for res in results:
        c, offers, error = res[:3]
        remark = res[3] if len(res) > 3 else None
        keep = []
        for o in offers:
            reason = why_not(o, settings)
            if reason is None:
                keep.append(o)
            elif reason == "lieu" and norm_url(o["url"]) not in known:
                data["ecartees"].append({"titre": o["titre"], "entreprise": c["nom"], "lieu": o["lieu"], "url": o["url"]})
        if not error and not offers:
            before = previous.get(c["cle"]) or {}
            if c["ats"] in EMPTY_LOOKS_LIKE_200:
                remark = "aucune offre : ce site répond ainsi pour une entreprise inconnue, vérifie l'identifiant"
            elif before.get("offres") == 0 and not before.get("erreur"):
                remark = "aucune offre deux passages de suite : vérifie l'adresse"
        entry = {"offres": len(offers), "retenues": len(keep), "erreur": error}
        if remark:
            entry["remarque"] = remark
        data["resultats"][c["cle"]] = entry
        for o in keep:
            online.add(o["url"])
            if norm_url(o["url"]) in known:
                if o["url"] in found:
                    found[o["url"]]["etat"] = "ajoutee"
                continue
            prev = found.get(o["url"], {})
            found[o["url"]] = {"titre": o["titre"], "entreprise": c["nom"], "cle": c["cle"], "lieu": o["lieu"], "contrat": o["contrat"],
                               "publiee": o["publiee"], "vue_le": prev.get("vue_le", today), "etat": prev.get("etat", "nouvelle")}
    mark_added(data, known)
    failed = {res[0]["cle"] for res in results if res[2]}
    for url in list(found):
        f = found[url]
        if f["etat"] in ("nouvelle", "ecartee") and url not in online and f.get("cle") not in failed:
            del found[url]            # gone from the board: nothing to keep
    data["ecartees"] = data["ecartees"][:40]
    data["verifie_le"] = datetime.now().isoformat(timespec="seconds")
    write_json(ENTREPRISES, data)
    return data


def new_offers(data: dict) -> list[dict]:
    return [{"url": u, **f} for u, f in data["trouvees"].items() if f["etat"] == "nouvelle"]


def mark(urls: list[str], state: str) -> tuple[list[str], list[str]]:
    """The veille sorted these found offers: « ecartee » (not for the person) or « ajoutee » (in offres.csv).
    -> (marked, unknown)."""
    if state not in ("ecartee", "ajoutee", "nouvelle"):
        raise ValueError(state)
    with verrou():                    # the app may write the same file meanwhile
        data = load()
        by_norm = {norm_url(u): u for u in data["trouvees"]}
        done, unknown = [], []
        for u in urls:
            key = u if u in data["trouvees"] else by_norm.get(norm_url(u))
            if key:
                data["trouvees"][key]["etat"] = state
                done.append(key)
            else:
                unknown.append(u)
        if done:
            write_json(ENTREPRISES, data)
    return done, unknown


def _summary(data: dict, companies: list[dict]) -> dict:
    names = {c["cle"]: c for c in companies}
    res = {k: {"nom": names.get(k, {}).get("nom", k), "site": ATS_LABEL.get(k.split(":")[0], ""), **r}
           for k, r in data["resultats"].items()}
    return {"verifie_le": data["verifie_le"], "nouvelles": new_offers(data), "ecartees_lieu": data.get("ecartees", []),
            "resultats": res}


def main(argv: list[str]) -> int:
    if argv[:1] == ["--marquer"]:
        if len(argv) < 3 or argv[1] not in ("ecartee", "ajoutee", "nouvelle"):
            print("usage : python3 app/entreprises.py --marquer ecartee|ajoutee <url> [<url>…]")
            return 2
        done, unknown = mark(argv[2:], argv[1])
        print(f"{len(done)} offre{'s' if len(done) > 1 else ''} marquée{'s' if len(done) > 1 else ''} « {argv[1]} ».")
        for u in unknown:
            print(f"! inconnue dans entreprises.json : {u}")
        return 0
    if argv[:1] == ["--synchro"]:
        with verrou():
            data = load()
            n = mark_added(data)
            if n:
                write_json(ENTREPRISES, data)
        print(f"{n} offre{'s' if n > 1 else ''} repérée{'s' if n > 1 else ''} désormais dans offres.csv.")
        return 0
    if argv[:1] == ["--detecter"]:
        from verifier import fetch
        for url in argv[1:]:
            code, body = fetch(url, limit=3_000_000)
            boards = scan_html(body) if code == 200 else []
            if code != 200:
                print(f"{url} : {_http_error(code, body)}")
            elif not boards:
                print(f"{url} : aucun site d'offres reconnu dans la page")
            for ats, slug in boards:
                print(f"{url} : {ATS_LABEL[ats]} ({slug}) — Adresse lue : {board_url(ats, slug)}")
        return 0
    data = run()
    companies = followed(data)
    if "--json" in argv:
        print(json.dumps(_summary(data, companies), ensure_ascii=False, indent=1))
        return 0
    fresh = new_offers(data)
    n = len(data["resultats"])
    print(f"{n} entreprise{'s' if n > 1 else ''} suivie{'s' if n > 1 else ''}, {len(fresh)} offre{'s' if len(fresh) > 1 else ''} à regarder.")
    for f in fresh:
        print(f"- {f['entreprise']} · {f['titre']} · {f['lieu'] or 'lieu non indiqué'}\n  {f['url']}")
    for k, r in data["resultats"].items():
        if r["erreur"] or r.get("remarque"):
            print(f"! {k} : {r['erreur'] or r['remarque']}")
    return 0


if __name__ == "__main__":
    from verrou import VerrouOccupe
    try:
        sys.exit(main(sys.argv[1:]))
    except VerrouOccupe as e:      # the app is writing: the veille tries again in a moment
        print(f"! {e}", file=sys.stderr)
        sys.exit(3)
