"""The answers of the first-launch setup (reglages.json), and what the app derives from them.

Everything specific to one person's search lives here instead of in the code: the pay threshold,
the period, the places, whether end-of-studies internships are fine. The veille reads the same file.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from datetime import date

from affinite import load_json, write_json
from chemins import REGLAGES

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
TYPES = {"stage": "Stage", "alternance": "Alternance", "emploi": "Premier emploi"}

DEFAUTS = {
    "version": 1,
    "configure_le": None,          # None: the setup screen is shown
    "recherche": "stage",
    "formation": {"ecole": "", "niveau": "", "fin_etudes": False},
    "periode": {"debut": "", "fin": "", "duree_mois": None, "souplesse": ""},   # "2027-05", "2027-08", 4
    "lieux": [],
    "teletravail": True,
    "etranger": False,
    "remuneration_min": None,      # €/month; None = no threshold
    "loyers": {},                  # place -> monthly rent the person expects there
    "domaines": [],
    "structures": [],
    "exclusions": [],              # sectors or practices to avoid (ethics)
    "langues": "",
    "points_forts": "",
    "points_faibles": "",
    "dossier_pieces": "",          # an extra folder of documents (its sub-folders are listed as pieces)
    "veille_horaires": "",         # shown in the app: « lun. et jeu. 9 h »
}

_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _merge(base: dict, data: dict) -> dict:
    out = {}
    for k, v in base.items():
        got = data.get(k, v) if isinstance(data, dict) else v
        out[k] = _merge(v, got) if isinstance(v, dict) and v and isinstance(got, dict) else got
    return out


def _int(v, lo: int, hi: int) -> int | None:
    try:
        n = int(str(v).strip()) if not isinstance(v, bool) and v not in ("", None) else None
    except (TypeError, ValueError):
        return None
    return n if n is not None and lo <= n <= hi else None


def normalize(r: dict) -> dict:
    """Values of the wrong type (an older file, a hand edit) -> the type the app expects, nothing lost
    that can be kept: « "duree_mois": "4" » becomes 4, « "lieux": "Paris, Lyon" » a list."""
    if not isinstance(r.get("formation"), dict):
        r["formation"] = dict(DEFAUTS["formation"])
    f = r["formation"]
    f["ecole"], f["niveau"], f["fin_etudes"] = _str(f.get("ecole"), 120), _str(f.get("niveau"), 120), bool(f.get("fin_etudes"))
    if not isinstance(r.get("periode"), dict):
        r["periode"] = dict(DEFAUTS["periode"])
    p = r["periode"]
    for k in ("debut", "fin"):
        p[k] = p[k] if isinstance(p.get(k), str) and _MONTH.match(p[k]) else ""
    p["duree_mois"] = _int(p.get("duree_mois"), 1, 36)
    p["souplesse"] = _str(p.get("souplesse"), 300)
    for k in ("lieux", "domaines", "structures", "exclusions"):
        r[k] = _list(r.get(k))
    for k in ("teletravail", "etranger"):
        r[k] = bool(r.get(k))
    r["remuneration_min"] = _int(r.get("remuneration_min"), 0, 100_000)
    loyers = r.get("loyers") if isinstance(r.get("loyers"), dict) else {}
    r["loyers"] = {_str(k, 60): n for k, v in loyers.items() if _str(k, 60) and (n := _int(v, 0, 100_000)) is not None}
    for k in ("recherche",):
        r[k] = r[k] if r.get(k) in TYPES else "stage"
    for k in ("langues", "points_forts", "points_faibles", "veille_horaires", "dossier_pieces"):
        r[k] = _str(r.get(k), 600)
    if not (isinstance(r.get("configure_le"), str) and r["configure_le"]):
        r["configure_le"] = None
    r["version"] = DEFAUTS["version"]
    return r


def load() -> dict:
    return normalize(_merge(DEFAUTS, load_json(REGLAGES, {})))


def configured() -> bool:
    return bool(load().get("configure_le"))


def _str(v, n=400) -> str:
    return " ".join(str(v).split())[:n] if isinstance(v, (str, int, float)) else ""


def _list(v, n=30) -> list[str]:
    if isinstance(v, str):
        v = re.split(r"[,\n;]", v)
    return [s for s in (_str(x, 120) for x in (v or [])[:n]) if s] if isinstance(v, (list, str)) else []


def clean(body: dict) -> tuple[dict | None, str | None]:
    """The setup form -> valid settings, or an error message in French. Unknown keys are dropped."""
    if not isinstance(body, dict):
        return None, "réglages invalides"
    r = load()
    if body.get("recherche") in TYPES:
        r["recherche"] = body["recherche"]
    f = body.get("formation") or {}
    r["formation"] = {"ecole": _str(f.get("ecole"), 120), "niveau": _str(f.get("niveau"), 120),
                      "fin_etudes": bool(f.get("fin_etudes"))}
    p = body.get("periode") or {}
    debut, fin = _str(p.get("debut"), 7), _str(p.get("fin"), 7)
    for v in (debut, fin):
        if v and not _MONTH.match(v):
            return None, "mois invalide (attendu : AAAA-MM)"
    if debut and fin and fin < debut:
        return None, "la fin de la période est avant son début"
    duree = p.get("duree_mois")
    if duree in ("", None):
        duree = months_between(debut, fin)
    try:
        duree = int(duree) if duree is not None else None
    except (TypeError, ValueError):
        return None, "durée invalide"
    if duree is not None and not 1 <= duree <= 36:
        return None, "durée invalide (de 1 à 36 mois)"
    r["periode"] = {"debut": debut, "fin": fin, "duree_mois": duree, "souplesse": _str(p.get("souplesse"), 300)}
    r["lieux"] = _list(body.get("lieux"))
    r["teletravail"] = bool(body.get("teletravail"))
    r["etranger"] = bool(body.get("etranger"))
    pay = body.get("remuneration_min")
    try:
        r["remuneration_min"] = int(pay) if pay not in ("", None) else None
    except (TypeError, ValueError):
        return None, "rémunération minimale invalide"
    loyers = body.get("loyers") or {}
    r["loyers"] = {}
    if isinstance(loyers, dict):
        for k, v in loyers.items():
            try:
                if _str(k, 60) and v not in ("", None) and int(v) >= 0:
                    r["loyers"][_str(k, 60)] = int(v)
            except (TypeError, ValueError):
                return None, f"loyer invalide pour {k}"
    for k in ("domaines", "structures", "exclusions"):
        r[k] = _list(body.get(k))
    for k in ("langues", "points_forts", "points_faibles", "veille_horaires"):
        r[k] = _str(body.get(k), 600)
    r["dossier_pieces"] = _str(body.get("dossier_pieces"), 400)
    r["configure_le"] = r.get("configure_le") or date.today().isoformat()
    return r, None


def save(r: dict) -> None:
    REGLAGES.parent.mkdir(parents=True, exist_ok=True)
    write_json(REGLAGES, r)


def months_between(debut: str, fin: str) -> int | None:
    """« 2027-05 » to « 2027-08 » is 4 months (both ends included)."""
    if not (_MONTH.match(debut or "") and _MONTH.match(fin or "")):
        return None
    (y1, m1), (y2, m2) = (map(int, debut.split("-")), map(int, fin.split("-")))
    return (y2 - y1) * 12 + m2 - m1 + 1


def month_label(ym: str) -> str:
    """« 2027-05 » -> « mai 2027 »."""
    if not _MONTH.match(ym or ""):
        return ""
    y, m = ym.split("-")
    return f"{MOIS[int(m) - 1]} {y}"


def period_label(r: dict) -> str:
    """« 4 mois, de mai à août 2027 »."""
    p = r["periode"]
    n = p.get("duree_mois")
    debut, fin = p.get("debut"), p.get("fin")
    span = ""
    if debut and fin:
        a, b = month_label(debut), month_label(fin)
        start = a.split()[0] if debut[:4] == fin[:4] else a
        span = f"{'d’' if start[0] in 'aeiouy' else 'de '}{start} à {b}"
    elif debut:
        span = f"à partir de {month_label(debut)}"
    return ", ".join(x for x in (f"{n} mois" if n else "", span) if x)


def fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()


def place_of(place: str, r: dict) -> str | None:
    """Which of the person's places an offer is in (to show the rent left), or None."""
    p = fold(place)
    return next((lieu for lieu in r.get("lieux", []) if fold(lieu) and fold(lieu) in p), None)


# ---------- the rules the app reads offers with, built from the settings ----------

def _num_words(ns) -> str:
    words = {3: "trois", 4: "quatre", 5: "cinq", 6: "six", 7: "sept", 8: "huit", 9: "neuf", 10: "dix", 11: "onze", 12: "douze"}
    return "|".join([str(n) for n in ns] + [words[n] for n in ns if n in words])


def rules(r: dict) -> dict:
    """Regexes for the flags and the stats. Labels are shown as is in the stats view."""
    n = r["periode"].get("duree_mois")
    debut = r["periode"].get("debut") or ""
    out = {}
    if n:
        longer = _num_words(range(n + 1, 13))
        out["duree_long"] = rf"\b({longer})\s*mois" if n < 12 else None
        out["duree_ok"] = (rf"\b{n} mois (est |sont )?(accept|possible)|\b{n} à \d+ mois|\b\d+ à {n} mois"
                           rf"|^{n} mois|\b{n} mois minimum|à partir de {n} mois|minimum {n} mois")
        out["duree"] = [(f"{n} mois possible", out["duree_ok"]),
                        (f"Moins de {n} mois", rf"\b({_num_words(range(1, n))})\s*mois") if n > 1 else None,
                        (f"Plus de {n} mois", out["duree_long"]) if out["duree_long"] else None]
        out["duree"] = [x for x in out["duree"] if x and x[1]]
    else:
        out["duree_long"] = out["duree_ok"] = None
        out["duree"] = [("3 mois ou moins", r"\b[1-3] mois"), ("4 à 5 mois", r"\b[45] mois"), ("6 mois ou plus", r"\b([6-9]|1[0-2]) mois")]
    if _MONTH.match(debut):
        y, m = int(debut[:4]), int(debut[5:])
        before = [MOIS[i] for i in range(m - 1)]
        pat = "|".join(re.escape(x).replace("é", "[ée]").replace("û", "[uû]") for x in before)
        later = "|".join(str(y + k) for k in range(1, 4))           # « début mars 2028 » is not too early
        out["debut_tot"] = (rf"(?:d[ée]but[^.;\n]{{0,40}}({pat})|d[èe]s ({pat}))(?!\w|\s+(?:{later})\b)|^(1er )?({pat}) {y}"
                            if before else None)
        here = MOIS[m - 1]
        out["debut"] = [(f"Avant {here}", f"{pat}|hiver|début {y}") if before else None,
                        (f"{here.capitalize()} ou après", rf"\b{here}\b|{MOIS[m % 12]}|été" if m in (5, 6, 7) else rf"\b{here}\b|{MOIS[m % 12]}"),
                        ("Flexible", r"flexible|à définir|à discuter")]
        out["debut"] = [x for x in out["debut"] if x]
    else:
        out["debut_tot"] = None
        out["debut"] = [("Flexible", r"flexible|à définir|à discuter")]
    end = r"\b(M2|Master 2|fin d[’']études|derni[eè]re année|doctorat|PhD|Bac\s?\+\s?5|dipl[oô]m\w* (attendu|prévu)|3e année)"
    # without settings the person's level is unknown: nothing to flag
    out["niveau_fin"] = None if r["formation"].get("fin_etudes") or not r.get("configure_le") else end
    out["niveau_ok"] = r"\bM1\b|Bac\s?\+\s?4|4e année|2e année|stage d['’]été|Master en cours|Bac\s?\+\s?3|M2 non exigé"
    out["niveau"] = [("Bac+4 ou M1 possible", out["niveau_ok"]),
                     ("Fin d’études, M2 ou doctorat", r"M2|Master 2|fin d|derni[eè]re année|doctorat|Bac\s?\+\s?5|dipl[oô]m"),
                     ("Master, sans précision", r"master|école d['’]ingénieur")]
    out["pay_min"] = r.get("remuneration_min")
    return out


# a duration the offer itself says can move
NEGOTIABLE = re.compile(r"flexib|à discuter|à définir|négociable|selon (ton|votre|le) (calendrier|cursus|école)"
                        r"|\b\d+\s*à\s*\d+\s*mois|durée (variable|adaptable)|stage d['’]été|summer intern", re.I)


def profil_markdown(r: dict, cv_info: dict | None = None) -> str:
    """The search profile in words, written from the setup answers. The veille reads it at each run;
    the person can rewrite it freely in the Profil view (it is only rewritten from the settings on request)."""
    kind = TYPES.get(r["recherche"], "Stage").lower()
    f, p = r["formation"], r["periode"]
    pay = r.get("remuneration_min")
    lines = ["# Profil de recherche", "",
             "Ce fichier sert de référence pour noter les offres. Il a été écrit à partir de la configuration de Filon :",
             "modifie-le librement, la veille le relit à chaque passage.", "", "## Critères fixes"]
    lines.append(f"- **Recherche :** {kind}" + (f", {period_label(r)}" if period_label(r) else "") + ".")
    if p.get("souplesse"):
        lines.append(f"- **Souplesse sur les dates :** {p['souplesse']}")
    if p.get("duree_mois"):
        lines.append(f"- **Durée :** les offres plus longues que {p['duree_mois']} mois sont gardées avec un point bloquant "
                     "« durée à négocier », pas écartées.")
    if f.get("ecole") or f.get("niveau"):
        lines.append(f"- **Formation :** {', '.join(x for x in (f.get('niveau'), f.get('ecole')) if x)}"
                     + (" (dernière année : les stages de fin d'études conviennent)." if f.get("fin_etudes")
                        else ". Pas en dernière année : les offres qui exigent une fin d'études ou un M2 sont signalées."))
    if r.get("langues"):
        lines.append(f"- **Langues :** {r['langues']}")
    lines += ["", "## Préférences"]
    where = ", ".join(r["lieux"]) or "non précisé"
    extra = [x for x in ("télétravail accepté" if r.get("teletravail") else "", "étranger possible" if r.get("etranger") else "étranger exclu") if x]
    lines.append(f"- **Lieux :** {where}" + (f" ({', '.join(extra)})" if extra else "") + ".")
    if pay:
        lines += [f"- **Rémunération : au moins {pay} € par mois.** C'est un critère fort.",
                  "  - Une offre qui annonce moins est notée 1 ou 2, avec le point signalé.",
                  "  - Une offre sans montant est gardée, avec « rémunération inconnue » : la question sera posée au recruteur."]
    if r.get("loyers"):
        lines.append("- **Loyer prévu :** " + ", ".join(f"{k} {v} €" for k, v in r["loyers"].items()) + " par mois.")
    if r["domaines"]:
        lines.append("- **Domaines et sujets :**")
        lines += [f"  - {d}" for d in r["domaines"]]
    if r["structures"]:
        lines.append(f"- **Types de structure :** {', '.join(r['structures'])}.")
    if r["exclusions"]:
        lines.append(f"- **À éviter (éthique, secteurs) :** {', '.join(r['exclusions'])}. Chaque offre reçoit une note éthique (✅, ⚠ ou ⛔).")
    if r.get("points_forts") or r.get("points_faibles"):
        lines += ["", "## Ce qu'il faut savoir pour les candidatures"]
        if r.get("points_forts"):
            lines.append(f"- **Points forts :** {r['points_forts']}")
        if r.get("points_faibles"):
            lines.append(f"- **Points faibles, à aborder franchement :** {r['points_faibles']}")
    lines += ["", "## CV",
              "Le texte du CV est dans `cv/cv.txt` (dossier de données). La veille s'en sert pour noter les offres et préparer les kits, "
              "sans jamais inventer d'expérience." if cv_info and cv_info.get("texte_present")
              else "Aucun CV fourni pour l'instant : ajoute-le depuis Profil, « Refaire la configuration ».",
              "", "## Barème de notation (de 1 à 5)",
              "- **5 :** sujet dans les domaines voulus, conditions remplies (lieu, période" + (", rémunération" if pay else "") + "), structure qui convient.",
              "- **4 :** pareil, avec un défaut léger : rémunération inconnue, durée à négocier, sujet un peu à côté.",
              "- **3 :** intéressant, mais un vrai point bloquant ou un sujet éloigné.",
              "- **2 :** plusieurs points bloquants.",
              "- **1 :** hors critères (lieu exclu, rémunération sous le seuil, secteur à éviter)."]
    return "\n".join(lines) + "\n"


def _section_end(lines: list[str], heading: str) -> int | None:
    """Index just past the last non-blank line of the section titled `heading`, or None."""
    if heading not in lines:
        return None
    i = lines.index(heading) + 1
    end = i
    while i < len(lines) and not lines[i].startswith("## "):
        if lines[i].strip():
            end = i + 1
        i += 1
    return end


def merge_profil(current: str, before: dict, after: dict, cv_info: dict | None = None) -> str:
    """The profile rewritten from the new settings, keeping what was added by hand or by the veille.

    The lines added to the profile are found against what the old settings wrote, and put back after
    the same line in the new text (else at the end of the same section, else in a closing section).
    Lines that were changed rather than added belong to the settings, which win."""
    fresh = profil_markdown(after, cv_info)
    old_gen = profil_markdown(before, cv_info).splitlines()
    cur = current.splitlines()
    new = fresh.splitlines()
    added: list[tuple[str | None, str | None, list[str]]] = []      # (line before, its section, added lines)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old_gen, cur, autojunk=False).get_opcodes():
        if op == "insert" or (op == "replace" and j2 - j1 > i2 - i1 and cur[j1:j1 + i2 - i1] == old_gen[i1:i2]):
            block = cur[j1 + (i2 - i1 if op == "replace" else 0):j2]
            anchor = cur[j1 + (i2 - i1) - 1] if op == "replace" else (old_gen[i1 - 1] if i1 else None)
            section = next((x for x in reversed(cur[:j1 + (i2 - i1 if op == "replace" else 0)]) if x.startswith("## ")), None)
            while block and not block[-1].strip():
                block.pop()
            if any(x.strip() for x in block):
                added.append((anchor, section, block))
    orphans: list[str] = []
    for anchor, section, block in reversed(added):          # from the bottom: earlier insertions keep their place
        label = re.match(r"- \*\*[^*]+\*\*", anchor or "")          # « - **Lieux :** », whose value changed
        same_label = next((k for k, x in enumerate(new) if label and x.startswith(label[0])), None)
        if anchor is not None and anchor.strip() and anchor in new:
            at = new.index(anchor) + 1
            new[at:at] = block
        elif same_label is not None:
            new[same_label + 1:same_label + 1] = block
        elif section and (end := _section_end(new, section)) is not None:
            new[end:end] = block
        else:
            orphans[:0] = block + [""]
    if orphans:
        new += ["", "## Ajouts conservés", "Lignes ajoutées à l'ancien profil, gardées quand il a été réécrit depuis la configuration :", ""]
        new += orphans
    tidy: list[str] = []                                    # one blank line around each heading, never two
    for line in (x.rstrip() for x in new):
        if line.startswith("#") and tidy and tidy[-1]:
            tidy.append("")
        if line or (tidy and tidy[-1]):
            tidy.append(line)
    return "\n".join(tidy).rstrip("\n") + "\n"
