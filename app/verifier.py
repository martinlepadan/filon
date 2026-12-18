#!/usr/bin/env python3
"""Vérifie que les annonces des offres en cours sont toujours en ligne.

Écrit en_ligne.json, dans le dossier de données :
  {"verifie_le": "2026-12-11T10:30:00",
   "offres": {"o-6": {"etat": "retiree", "detail": "HTTP 410", "verifie_le": "..."}}}

États :
  en_ligne   la page ou l'API du site carrière répond et liste encore le poste
  retiree    404 ou 410, poste absent de l'API, page qui dit « plus disponible » ou page d'erreur,
             ou redirection vers la liste des offres
  inconnu    accès refusé (403, connexion requise), délai dépassé, page muette, redirection ailleurs

Pour les sites carrière connus, l'API publique fait foi (Ashby, Greenhouse, Lever et leurs instances
européennes, Workable, Workday). Les annonces d'un même site sont lues l'une après l'autre. Une réponse
429 (trop de requêtes) est retentée après la pause que le site demande, sauf sur Workday et Workable où
une relance aggrave le blocage ; après un 429, les autres annonces de ce site ne sont pas demandées
pendant ce passage.

Agrégateurs (HelloWork, Indeed, APEC, JobTeaser, Welcome to the Jungle, LinkedIn) : ils refusent les
lectures automatiques (403 ou connexion requise). Leurs annonces sont « non vérifiables » sans requête :
à vérifier soi-même, ou à remplacer par l'adresse de l'annonce sur le site carrière de la structure.
Ne lit que des pages publiques ; n'envoie rien, ne remplit aucun formulaire.

  python3 app/verifier.py            vérifie les offres qui ne sont pas closes, affiche un résumé
  python3 app/verifier.py --json     même chose, résumé en JSON
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import math
import re
import socket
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
    r"|annonce (expirée|supprimée)|plus d['’]actualité|ne peut pas être trouvée|page (introuvable|non trouvée)"
    r"|page not found|cette offre n['’](est plus|existe plus|existe pas)|n['’]existe plus",
    re.I,
)
# the title of an error page: starts with the error, or says the page is not found (a job about « error analysis » is not one)
# Two steps, both linear: the title first (bounded), then what it says. A single pattern with two [^<]* around
# the « not found » words backtracked quadratically on a long title, which a hostile page could send.
TITLE = re.compile(r"<title[^>]{0,200}>([^<]{0,300})</title>", re.I)
ERROR_START = re.compile(r"\s*(?:(?:erreur|error)(?:\s{0,3}\d{3})?\s*(?:[-–—:|]|$)|404\b)", re.I)
ERROR_WORDS = re.compile(r"not found|introuvable|non trouvée|n['’]existe pas", re.I)


def error_title(body: str) -> str | None:
    """The title of the page if it is an error page's, else None."""
    m = TITLE.search(body)
    if not m:
        return None
    title = m[1]
    return title if ERROR_START.match(title) or ERROR_WORDS.search(title) else None
# sites that refuse automated reads: not asked, said « non vérifiable » with the reason
AGGREGATORS = {"hellowork.com": "HelloWork", "indeed.": "Indeed", "apec.fr": "l'APEC", "jobteaser.com": "JobTeaser",
               "welcometothejungle.com": "Welcome to the Jungle", "linkedin.com": "LinkedIn"}
NO_RETRY_HOSTS = ("myworkdayjobs.com", "workable.com")


def retry_after(value: str | None, attempt: int) -> float:
    """Seconds to wait before trying again: the site's Retry-After when it gives a number, else 10 s, 20 s."""
    try:
        wait = float(value or "")
    except ValueError:
        wait = math.nan
    if not math.isfinite(wait):          # « nan » or « inf » would break time.sleep
        wait = 10.0 * (attempt + 1)
    return min(max(wait, 1.0), MAX_WAIT)


def public_url(url: str) -> bool:
    """http(s) towards public addresses only. This script runs outside Claude's sandbox and reads its
    addresses from the data folder: no file://, and nothing on this machine or the local network."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or None, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError, ValueError):
        return False
    return all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos)


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not public_url(newurl):
            raise urllib.error.URLError("redirection vers une adresse non publique")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _check_peer(conn: http.client.HTTPConnection) -> None:
    """The address actually connected to, checked before anything is sent: the name could resolve to a
    public address for public_url, then to this machine for the connection (DNS rebinding).
    Through a proxy the peer is the proxy, which resolves the name itself: nothing to check here."""
    if getattr(conn, "_tunnel_host", None):
        return
    if not ipaddress.ip_address(conn.sock.getpeername()[0].split("%")[0]).is_global:
        conn.sock.close()
        raise OSError("adresse non publique")


class _CheckedHTTP(http.client.HTTPConnection):
    def connect(self):
        super().connect()
        _check_peer(self)


class _CheckedHTTPS(http.client.HTTPSConnection):
    def connect(self):
        super().connect()
        _check_peer(self)


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_CheckedHTTP, req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_CheckedHTTPS, req, context=self._context)


_OPENER = urllib.request.build_opener(_PublicRedirects, _HTTPHandler, _HTTPSHandler)


def _open(url: str, limit: int, data: dict | None, retries: int, accept: str | None) -> tuple[int, str, str]:
    """(status, body, final address after redirects). data: a JSON body, sent by POST."""
    if not public_url(url):
        return 0, "adresse non publique", url
    headers = {"User-Agent": UA, "Accept-Language": "fr,en;q=0.8"}
    if accept:
        headers["Accept"] = accept
    payload = None
    if data is not None:
        payload = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
        headers.setdefault("Accept", "application/json")
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST" if payload is not None else "GET")
    for attempt in range(retries + 1):
        try:
            with _OPENER.open(req, timeout=TIMEOUT) as r:
                return r.status, r.read(limit).decode("utf-8", "replace"), r.geturl()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < retries:
                time.sleep(retry_after(e.headers.get("Retry-After"), attempt))
                continue
            return e.code, "", url
        except Exception as e:  # timeout, DNS, TLS
            return 0, "adresse non publique" if "adresse non publique" in str(e) else type(e).__name__, url
    return 0, "trop d'essais", url


def fetch(url: str, limit: int = 600_000, data: dict | None = None, retries: int | None = None,
          accept: str | None = None) -> tuple[int, str]:
    """limit: a page is read in part (the « no longer available » text is near the top), an API answer whole.
    retries: new tries after a 429 or 503 (none by default on Workday and Workable)."""
    if retries is None:
        retries = 0 if any(h in urlsplit(url).netloc for h in NO_RETRY_HOSTS) else RETRIES
    return _open(url, limit, data, retries, accept)[:2]


def fetch_page(url: str) -> tuple[int, str, str]:
    """A job page: (status, start of the page, final address)."""
    return _open(url, 600_000, None, RETRIES, None)


def aggregator(url: str) -> str | None:
    host = urlsplit(url).netloc.lower()
    return next((name for part, name in AGGREGATORS.items() if part in host), None)


def via_api(url: str) -> tuple[str, str] | None:
    """Known career sites: ask their public API. None when the URL is not one of them.

    Their pages are JavaScript shells that answer 200 even for a removed job: when the API
    cannot tell, the answer is « inconnu », never a fallback to the page.
    """
    silent = ("inconnu", "l'API du site carrière ne répond pas")
    limited = ("inconnu", "le site limite les requêtes (429)")
    m = re.match(r"https://jobs\.ashbyhq\.com/([^/]+)/([0-9a-f-]{36})", url)
    if m:
        org, uuid = m.groups()
        code, body = fetch(f"https://api.ashbyhq.com/posting-api/job-board/{org}", limit=50_000_000)
        if code != 200:
            return limited if code == 429 else silent
        try:
            ids = {j.get("id") for j in json.loads(body).get("jobs", [])}
        except (json.JSONDecodeError, AttributeError):
            return silent
        return ("en_ligne", "listée par l'API Ashby") if uuid in ids else ("retiree", "absente de l'API Ashby")
    m = re.match(r"https://(?:job-boards|boards)(\.eu)?\.greenhouse\.io/([^/]+)/jobs/(\d+)", url)
    if m:
        code, _ = fetch(f"https://boards-api.greenhouse.io/v1/boards/{m[2]}/jobs/{m[3]}")
        if m[1]:     # European board: the API may not know it, a 404 proves nothing
            return ("en_ligne", "API Greenhouse") if code == 200 else limited if code == 429 else silent
        return {200: ("en_ligne", "API Greenhouse"), 404: ("retiree", "absente de l'API Greenhouse"), 429: limited}.get(code, silent)
    m = re.match(r"https://jobs\.(eu\.)?lever\.co/([^/]+)/([0-9a-f-]{36})", url)
    if m:
        code, _ = fetch(f"https://api.{m[1] or ''}lever.co/v0/postings/{m[2]}/{m[3]}")
        return {200: ("en_ligne", "API Lever"), 404: ("retiree", "absente de l'API Lever"), 429: limited}.get(code, silent)
    m = re.match(r"https://apply\.workable\.com/([^/]+)/j/([0-9A-Za-z]+)", url)
    if m:
        code, body = fetch(f"https://apply.workable.com/api/v1/widget/accounts/{m[1]}", limit=50_000_000)
        if code != 200:
            return limited if code == 429 else silent
        try:
            codes = {str(j.get("shortcode", "")).upper() for j in json.loads(body).get("jobs", [])}
        except (json.JSONDecodeError, AttributeError):
            return silent
        return ("en_ligne", "listée par l'API Workable") if m[2].upper() in codes else ("retiree", "absente de l'API Workable")
    m = re.match(r"https://(([^./]+)\.wd\d+\.myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)/job/([^?#]+)", url)
    if m:
        host, tenant, site, path = m.groups()
        code, _ = fetch(f"https://{host}/wday/cxs/{tenant}/{site}/job/{path.rstrip('/')}")
        if code == 429:
            return ("inconnu", "l'API Workday limite les requêtes (429)")
        return {200: ("en_ligne", "API Workday"), 404: ("retiree", "absente de l'API Workday")}.get(code, silent)
    return None


def _job_id(url: str) -> str:
    """The part of a job address that names the job: its last path segment with a digit."""
    parts = [p for p in urlsplit(url).path.split("/") if p]
    return next((p for p in reversed(parts) if re.search(r"\d", p)), "")


def redirect_verdict(url: str, final: str) -> dict | None:
    """A job address that now leads elsewhere: back to the list of offers (removed), or somewhere else (unknown)."""
    a, b = urlsplit(url), urlsplit(final)
    if not final or (a.netloc.lower().removeprefix("www."), a.path.rstrip("/")) == (b.netloc.lower().removeprefix("www."), b.path.rstrip("/")):
        return None
    job = _job_id(url)
    if not job or job in final:
        return None                       # same job, address tidied (language, slug, https)
    up = a.path.rstrip("/")
    if b.netloc.lower().removeprefix("www.") == a.netloc.lower().removeprefix("www.") and (
            b.path.rstrip("/") == "" or up.startswith(b.path.rstrip("/") + "/")):
        return {"etat": "retiree", "detail": f"renvoie vers la liste des offres ({final[:120]})"}
    return {"etat": "inconnu", "detail": f"renvoie ailleurs ({final[:120]})"}


def check(url: str) -> dict:
    if not re.match(r"https?://", url or ""):
        return {"etat": "inconnu", "detail": "pas de lien direct"}
    name = aggregator(url)
    if name:
        return {"etat": "inconnu", "detail": f"{name} refuse les vérifications automatiques : à vérifier toi-même"}
    api = via_api(url)
    if api:
        return {"etat": api[0], "detail": api[1]}
    code, body, final = fetch_page(url)
    if code in (404, 410):
        return {"etat": "retiree", "detail": f"HTTP {code}"}
    if code == 200:
        moved = redirect_verdict(url, final)
        if moved:
            return moved
        m = GONE_TEXT.search(body)
        if m:
            return {"etat": "retiree", "detail": f"la page dit « {m.group(0)} »"}
        t = error_title(body)
        if t:
            return {"etat": "retiree", "detail": f"page d'erreur (titre « {' '.join(t.split())[:60]} »)"}
        return {"etat": "en_ligne", "detail": "page accessible"}
    return {"etat": "inconnu", "detail": f"HTTP {code}" if code else f"pas de réponse ({body})"}


def open_offers() -> list[dict]:
    from server import read_csv, status_of   # same reading of the statut column as the app
    return [r for r in read_csv(OFFRES)[1] if status_of(r.get("statut", "")) != "clos"]


def check_all(urls: list[str]) -> list[dict]:
    """Sites in parallel, but one request at a time on each site: four offers on the same
    career site, asked at once, are what made Workday answer 429. After a 429, the other
    offers of that site wait for the next run."""
    by_host: dict[str, list[int]] = {}
    for i, url in enumerate(urls):
        by_host.setdefault(urlsplit(url).netloc.lower(), []).append(i)
    results: list[dict] = [{}] * len(urls)

    def one_site(indexes: list[int]) -> None:
        limited = False
        for n, i in enumerate(indexes):
            if limited:
                results[i] = {"etat": "inconnu", "detail": "le site limite les requêtes (429) : pas redemandé pendant ce passage"}
                continue
            if n:
                time.sleep(SPACING)
            results[i] = check(urls[i])
            limited = "429" in results[i].get("detail", "")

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
        res["url"] = r.get("url", "").strip()
        data["offres"][oid] = res
    write_json(EN_LIGNE, data)
    return data


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n > 1 else ''}"


def summary(data: dict) -> str:
    """Removed offers, then the offers that could not be checked, grouped by site with the reason."""
    offres = data["offres"]
    gone = [k for k, v in offres.items() if v["etat"] == "retiree"]
    unknown = [k for k, v in offres.items() if v["etat"] == "inconnu"]
    lines = [f"Annonces vérifiées le {data['verifie_le']} : {len(offres)} suivies, "
             f"{_plural(len(gone), 'retirée')}, {_plural(len(unknown), 'non vérifiable')}."]
    lines += [f"  retirée : {k} ({offres[k]['detail']})" for k in gone]
    by_site: dict[str, list[str]] = {}
    for k in unknown:
        site = urlsplit(offres[k].get("url", "")).netloc.lower().removeprefix("www.") or "sans lien"
        by_site.setdefault(site, []).append(k)
    for site, ids in sorted(by_site.items()):
        lines.append(f"  non vérifiable sur {site} : {', '.join(ids)} ({offres[ids[0]]['detail']})")
    return "\n".join(lines)


if __name__ == "__main__":
    out = run()
    print(json.dumps(out, ensure_ascii=False, indent=1) if "--json" in sys.argv else summary(out))
