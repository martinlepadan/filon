#!/usr/bin/env python3
"""Vérifie que les annonces des offres en cours sont toujours en ligne.

Écrit en_ligne.json (dans filon/) :
  {"verifie_le": "2026-12-11T10:30:00",
   "offres": {"o-6": {"etat": "retiree", "detail": "HTTP 410", "verifie_le": "..."}}}

États :
  en_ligne   la page ou l'API du site carrière répond et liste encore le poste
  retiree    404 ou 410, poste absent de l'API, ou page qui dit « plus disponible »
  inconnu    accès refusé (403, connexion requise), délai dépassé, page muette

Pour les sites carrière connus, l'API publique fait foi (Ashby, Greenhouse, Lever, Workday).
Les annonces d'un même site sont lues l'une après l'autre, et une réponse 429 (trop de
requêtes) est retentée après la pause que le site demande.
Ne lit que des pages publiques ; n'envoie rien, ne remplit aucun formulaire.

  python3 app/verifier.py            vérifie les offres qui ne sont pas closes, affiche un résumé
  python3 app/verifier.py --json     même chose, résumé en JSON
"""

from __future__ import annotations

import json
import math
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from affinite import load_json, write_json  # noqa: E402
from chemins import EN_LIGNE, OFFRES  # noqa: E402
UA = "Mozilla/5.0 (X11; Linux x86_64) Filon/1.0 (verification d'annonces)"
TIMEOUT = 15
RETRIES = 2          # after a 429 or 503
MAX_WAIT = 30        # seconds, whatever Retry-After asks
SPACING = 1.0        # seconds between two requests to the same site
GONE_TEXT = re.compile(
    r"no longer (available|accepting|open)|position (has been )?(filled|closed)|job (is )?(not found|closed|expired)"
    r"|this job (has|is) (expired|closed)|n['’]est plus (disponible|en ligne|active)|offre (expirée|clôturée|pourvue|n'existe plus)"
    r"|annonce (expirée|supprimée)|plus d['’]actualité",
    re.I,
)


def retry_after(value: str | None, attempt: int) -> float:
    """Seconds to wait before trying again: the site's Retry-After when it gives a number, else 10 s, 20 s."""
    try:
        wait = float(value or "")
    except ValueError:
        wait = math.nan
    if not math.isfinite(wait):          # « nan » or « inf » would break time.sleep
        wait = 10.0 * (attempt + 1)
    return min(max(wait, 1.0), MAX_WAIT)


def fetch(url: str, limit: int = 600_000) -> tuple[int, str]:
    """limit: a page is read in part (the « no longer available » text is near the top), an API answer whole."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr,en;q=0.8"})
    for attempt in range(RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.status, r.read(limit).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < RETRIES:
                time.sleep(retry_after(e.headers.get("Retry-After"), attempt))
                continue
            return e.code, ""
        except Exception as e:  # timeout, DNS, TLS
            return 0, type(e).__name__
    return 0, "trop d'essais"


def via_api(url: str) -> tuple[str, str] | None:
    """Known career sites: ask their public API. None when the URL is not one of them.

    Their pages are JavaScript shells that answer 200 even for a removed job: when the API
    cannot tell, the answer is « inconnu », never a fallback to the page.
    """
    silent = ("inconnu", "l'API du site carrière ne répond pas")
    m = re.match(r"https://jobs\.ashbyhq\.com/([^/]+)/([0-9a-f-]{36})", url)
    if m:
        org, uuid = m.groups()
        code, body = fetch(f"https://api.ashbyhq.com/posting-api/job-board/{org}", limit=50_000_000)
        if code != 200:
            return silent
        try:
            ids = {j.get("id") for j in json.loads(body).get("jobs", [])}
        except json.JSONDecodeError:
            return silent
        return ("en_ligne", "listée par l'API Ashby") if uuid in ids else ("retiree", "absente de l'API Ashby")
    m = re.match(r"https://(?:job-boards|boards)\.greenhouse\.io/([^/]+)/jobs/(\d+)", url)
    if m:
        code, _ = fetch(f"https://boards-api.greenhouse.io/v1/boards/{m[1]}/jobs/{m[2]}")
        return {200: ("en_ligne", "API Greenhouse"), 404: ("retiree", "absente de l'API Greenhouse")}.get(code, silent)
    m = re.match(r"https://jobs\.lever\.co/([^/]+)/([0-9a-f-]{36})", url)
    if m:
        code, _ = fetch(f"https://api.lever.co/v0/postings/{m[1]}/{m[2]}")
        return {200: ("en_ligne", "API Lever"), 404: ("retiree", "absente de l'API Lever")}.get(code, silent)
    m = re.match(r"https://(([^./]+)\.wd\d+\.myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)/job/([^?#]+)", url)
    if m:
        host, tenant, site, path = m.groups()
        code, _ = fetch(f"https://{host}/wday/cxs/{tenant}/{site}/job/{path.rstrip('/')}")
        if code == 429:
            return ("inconnu", "l'API Workday limite les requêtes (429)")
        return {200: ("en_ligne", "API Workday"), 404: ("retiree", "absente de l'API Workday")}.get(code, silent)
    return None


def check(url: str) -> dict:
    if not re.match(r"https?://", url or ""):
        return {"etat": "inconnu", "detail": "pas de lien direct"}
    api = via_api(url)
    if api:
        return {"etat": api[0], "detail": api[1]}
    code, body = fetch(url)
    if code in (404, 410):
        return {"etat": "retiree", "detail": f"HTTP {code}"}
    if code == 200:
        m = GONE_TEXT.search(body)
        if m:
            return {"etat": "retiree", "detail": f"la page dit « {m.group(0)} »"}
        return {"etat": "en_ligne", "detail": "page accessible"}
    return {"etat": "inconnu", "detail": f"HTTP {code}" if code else f"pas de réponse ({body})"}


def open_offers() -> list[dict]:
    from server import read_csv, status_of   # same reading of the statut column as the app
    return [r for r in read_csv(OFFRES)[1] if status_of(r.get("statut", "")) != "clos"]


def check_all(urls: list[str]) -> list[dict]:
    """Sites in parallel, but one request at a time on each site: four offers on the same
    career site, asked at once, are what made Workday answer 429."""
    by_host: dict[str, list[int]] = {}
    for i, url in enumerate(urls):
        by_host.setdefault(urlsplit(url).netloc.lower(), []).append(i)
    results: list[dict] = [{}] * len(urls)

    def one_site(indexes: list[int]) -> None:
        for n, i in enumerate(indexes):
            if n:
                time.sleep(SPACING)
            results[i] = check(urls[i])

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(one_site, by_host.values()))
    return results


def run() -> dict:
    offers = open_offers()
    now = datetime.now().isoformat(timespec="seconds")
    results = check_all([r.get("url", "").strip() for r in offers])
    previous = load_json(EN_LIGNE, {}).get("offres", {})
    data = {"verifie_le": now, "offres": {}}   # closed offers drop out
    for r, res in zip(offers, results):
        oid = f"o-{r['id'].strip()}"
        prev = previous.get(oid, {})
        if res["etat"] == "inconnu" and prev.get("etat") in ("en_ligne", "retiree"):
            # an unreachable page says nothing new: keep the last known state, note the attempt
            base = re.sub(r"\s*\(dernier essai : .*\)$", "", prev.get("detail", ""))
            res = {**prev, "detail": f"{base} (dernier essai : {res['detail']})".strip()}
        else:
            res["verifie_le"] = now
        data["offres"][oid] = res
    write_json(EN_LIGNE, data)
    return data


def summary(data: dict) -> str:
    offres = data["offres"]
    gone = [k for k, v in offres.items() if v["etat"] == "retiree"]
    unknown = [k for k, v in offres.items() if v["etat"] == "inconnu"]
    lines = [f"Annonces vérifiées le {data['verifie_le']} : {len(offres)} suivies, {len(gone)} retirée{"s" * (len(gone) > 1)}, {len(unknown)} non vérifiable{"s" * (len(unknown) > 1)}."]
    lines += [f"  retirée : {k} ({offres[k]['detail']})" for k in gone]
    return "\n".join(lines)


if __name__ == "__main__":
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=1) if "--json" in sys.argv else summary(out))
