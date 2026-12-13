#!/usr/bin/env python3
"""Vérifie que les annonces des offres en cours sont toujours en ligne.

Écrit en_ligne.json (dans filon/) :
  {"verifie_le": "2026-12-11T10:30:00",
   "offres": {"o-6": {"etat": "retiree", "detail": "HTTP 410", "verifie_le": "..."}}}

États :
  en_ligne   la page ou l'API du site carrière répond et liste encore le poste
  retiree    404 ou 410, poste absent de l'API, ou page qui dit « plus disponible »
  inconnu    accès refusé (403, connexion requise), délai dépassé, page muette

Pour les sites carrière connus, l'API publique fait foi (Ashby, Greenhouse, Lever).
Ne lit que des pages publiques ; n'envoie rien, ne remplit aucun formulaire.

  python3 app/verifier.py            vérifie les offres qui ne sont pas closes, affiche un résumé
  python3 app/verifier.py --json     même chose, résumé en JSON
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from affinite import load_json, write_json  # noqa: E402
from chemins import EN_LIGNE, OFFRES  # noqa: E402
UA = "Mozilla/5.0 (X11; Linux x86_64) Filon/1.0 (verification d'annonces)"
TIMEOUT = 15
GONE_TEXT = re.compile(
    r"no longer (available|accepting|open)|position (has been )?(filled|closed)|job (is )?(not found|closed|expired)"
    r"|this job (has|is) (expired|closed)|n['’]est plus (disponible|en ligne|active)|offre (expirée|clôturée|pourvue|n'existe plus)"
    r"|annonce (expirée|supprimée)|plus d['’]actualité",
    re.I,
)


def fetch(url: str, limit: int = 600_000) -> tuple[int, str]:
    """limit: a page is read in part (the « no longer available » text is near the top), an API answer whole."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr,en;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read(limit).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # timeout, DNS, TLS
        return 0, type(e).__name__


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


def run() -> dict:
    offers = open_offers()
    now = datetime.now().isoformat(timespec="seconds")
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda r: check(r.get("url", "").strip()), offers))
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
