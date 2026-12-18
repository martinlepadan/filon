#!/usr/bin/env python3
"""Add offers to offres.csv, or change fields of one, without ever overwriting what the app changed.

The veille calls this script rather than rewriting offres.csv itself. Under the lock shared with the
app (verrou.py), it reads the file again, gives the next ids, and writes it atomically.

  python3 app/ajouter_offres.py nouvelles.json
      nouvelles.json: a JSON list of offers. Keys: the columns of offres.csv except « id »
      (date_vue, structure, intitule, lieu, duree, date_limite, url, note, statut, projet_a_mettre_en_avant, notes).
      « structure » and « intitule » are required. date_vue defaults to today, statut to « nouvelle ».
      An offer whose URL is already in offres.csv (or earlier in the list) is skipped.
      « - » instead of a file name reads the JSON from the standard input.

  python3 app/ajouter_offres.py --maj o-12 statut=envoyé "notes+=Aussi publiée sur hellowork (2026-12-18)."
      change fields of offer o-12 (« 12 » works too): champ=valeur replaces, champ+=texte appends
      (after a space).

Options: --json prints the result as JSON; --essai shows what would be done and writes nothing.

Output, one line per offer, in the order given:
  ajoutée o-14 https://…
  doublon o-5 https://…          (the id is the offer already in offres.csv)
then a summary line. With --maj: « modifiée o-12 : statut, notes ».

Nothing is written when the input has a mistake (unknown column, missing title…): fix it and run again.
Exit codes: 0 done (also when every offer was a duplicate), 1 input or file problem, 3 data folder busy.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chemins import OFFRES, OFFRES_HEADER  # noqa: E402
from verrou import VerrouOccupe, verrou  # noqa: E402


class Erreur(Exception):
    pass


# ---------- offres.csv, read as the app reads it ----------

def read_offres() -> tuple[list[str], list[dict]]:
    """(header, rows). Same tolerance as the app: a BOM, a spreadsheet's « , » or Windows-1252, short
    rows (missing values are empty), long rows (extra fields go back into the last column, nothing lost)."""
    if not OFFRES.exists():
        return list(OFFRES_HEADER), []
    raw = OFFRES.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    first = text.split("\n", 1)[0]
    delim = ";" if ";" in first else "," if "," in first else "\t" if "\t" in first else ";"
    records = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=delim) if r]
    if not records:
        return list(OFFRES_HEADER), []
    header = [h.strip() for h in records[0]]
    if "id" not in header:
        raise Erreur("offres.csv n'a pas de colonne « id » : corrige l'en-tête avant d'ajouter des offres")
    rows = []
    for rec in records[1:]:
        if len(rec) > len(header):
            rec = rec[:len(header) - 1] + [";".join(rec[len(header) - 1:])]
        rows.append({h: (rec[i] if i < len(rec) else "") for i, h in enumerate(header)})
    return header, rows


def write_offres(header: list[str], rows: list[dict]) -> None:
    fd, tmp = tempfile.mkstemp(dir=OFFRES.parent, prefix=".tmp-", suffix=".csv")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";", lineterminator="\n")
            w.writerow(header)
            w.writerows([r.get(h, "") for h in header] for r in rows)
        os.replace(tmp, OFFRES)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def norm_url(url: str) -> str:
    """Same ad, same key: no fragment, no trailing slash, host in lower case. The query stays
    (some boards put the offer's id there)."""
    url = (url or "").strip().split("#", 1)[0].rstrip("/")
    m = re.match(r"(?i)(https?://)([^/?]+)(.*)", url)
    return (m[1].lower() + m[2].lower() + m[3]) if m else url


def numeric_ids(rows: list[dict]) -> list[int]:
    return [int(r["id"]) for r in rows if (r.get("id") or "").strip().isdigit()]


# ---------- the two commands ----------

def _value(v, where: str) -> str:
    if v is None:
        return ""
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        raise Erreur(f"{where} : valeur attendue en texte")
    return " ".join(str(v).split())


def check_offers(data, header: list[str]) -> list[dict]:
    """The input -> clean rows (without id), or Erreur naming every problem."""
    if not isinstance(data, list):
        raise Erreur("le JSON doit être une liste d'offres")
    problems, out = [], []
    allowed = [h for h in header if h != "id"]
    for n, o in enumerate(data, 1):
        if not isinstance(o, dict):
            problems.append(f"offre {n} : un objet est attendu")
            continue
        if "id" in o:
            problems.append(f"offre {n} : ne donne pas d'« id », le script les attribue")
        unknown = [k for k in o if k != "id" and k not in allowed]
        if unknown:
            problems.append(f"offre {n} : colonne inconnue {', '.join(unknown)} (colonnes : {', '.join(allowed)})")
        try:
            row = {k: _value(v, f"offre {n}, {k}") for k, v in o.items() if k in allowed}
        except Erreur as e:
            problems.append(str(e))
            continue
        for k in ("structure", "intitule"):
            if k in allowed and not row.get(k):
                problems.append(f"offre {n} : « {k} » est obligatoire")
        if row.get("note") and row["note"] not in ("1", "2", "3", "4", "5"):
            problems.append(f"offre {n} : note de 1 à 5 attendue")
        if "date_vue" in allowed and not row.get("date_vue"):
            row["date_vue"] = date.today().isoformat()
        if "statut" in allowed and not row.get("statut"):
            row["statut"] = "nouvelle"
        out.append(row)
    if problems:
        raise Erreur("rien n'a été ajouté :\n  " + "\n  ".join(problems))
    return out


def add(data, essai: bool = False) -> dict:
    """{"ajoutees": [{"id", "url", "intitule"}], "doublons": [{"id", "url", "intitule"}], "ordre": [(what, id, url)]}"""
    with verrou():
        header, rows = read_offres()
        offers = check_offers(data, header)
        known = {norm_url(r.get("url", "")): f"o-{(r.get('id') or '').strip()}" for r in rows if (r.get("url") or "").strip()}
        nxt = max(numeric_ids(rows) + [0]) + 1
        result = {"ajoutees": [], "doublons": [], "ordre": []}
        for o in offers:
            key = norm_url(o.get("url", ""))
            short = {"url": o.get("url", ""), "intitule": o.get("intitule", "")}
            if key and key in known:
                result["doublons"].append({"id": known[key], **short})
                result["ordre"].append(("doublon", known[key], short["url"]))
                continue
            rows.append({**{h: "" for h in header}, **o, "id": str(nxt)})
            result["ajoutees"].append({"id": f"o-{nxt}", **short})
            result["ordre"].append(("ajoutée", f"o-{nxt}", short["url"]))
            if key:
                known[key] = f"o-{nxt}"
            nxt += 1
        if result["ajoutees"] and not essai:
            write_offres(header, rows)
            _mark_found()
    return result


def _mark_found() -> None:
    """The offers just added that entreprises.py had found become « ajoutee » there: never notified again
    (what `entreprises.py --synchro` does). Called under the lock; a failure here never undoes the adding."""
    try:
        import entreprises
        from affinite import write_json
        data = entreprises.load()
        if entreprises.mark_added(data):
            write_json(entreprises.ENTREPRISES, data)
    except Exception as e:                      # noqa: BLE001 - offres.csv is written, that is what matters
        print(f"! entreprises.json non mis à jour : {e}", file=sys.stderr)


def update(offer_id: str, changes: list[str], essai: bool = False) -> list[str]:
    """Apply champ=valeur / champ+=texte to one offer -> the fields changed."""
    m = re.fullmatch(r"(?:o-)?(\d+)", offer_id.strip())
    if not m:
        raise Erreur(f"id invalide : {offer_id} (attendu : o-12 ou 12)")
    num = m[1]
    if not changes:
        raise Erreur("rien à modifier : donne au moins un champ=valeur")
    with verrou():
        header, rows = read_offres()
        found = [r for r in rows if (r.get("id") or "").strip() == num]
        if not found:
            raise Erreur(f"aucune offre o-{num} dans offres.csv")
        if len(found) > 1:
            raise Erreur(f"l'id {num} est utilisé {len(found)} fois dans offres.csv : corrige le doublon d'abord")
        row, done = found[0], []
        for change in changes:
            cm = re.fullmatch(r"([a-z_]+)(\+?=)(.*)", change, re.S)
            if not cm:
                raise Erreur(f"« {change} » : attendu champ=valeur ou champ+=texte")
            field, op, value = cm[1], cm[2], " ".join(cm[3].split())
            if field == "id" or field not in header:
                raise Erreur(f"champ inconnu ou interdit : {field} (colonnes : {', '.join(h for h in header if h != 'id')})")
            if field == "note" and value and value not in ("1", "2", "3", "4", "5"):
                raise Erreur("note de 1 à 5 attendue")
            row[field] = (f"{row[field]} {value}".strip() if row.get(field) else value) if op == "+=" else value
            done.append(field)
        if not essai:
            write_offres(header, rows)
    return list(dict.fromkeys(done))


def main(argv: list[str]) -> int:
    as_json, essai = "--json" in argv, "--essai" in argv
    args = [a for a in argv if a not in ("--json", "--essai")]
    try:
        if args[:1] == ["--maj"]:
            if len(args) < 3:
                raise Erreur("usage : ajouter_offres.py --maj o-12 champ=valeur [champ+=texte …]")
            fields = update(args[1], args[2:], essai)
            oid = "o-" + re.sub(r"^o-", "", args[1].strip())
            print(json.dumps({"modifiee": oid, "champs": fields}, ensure_ascii=False) if as_json
                  else f"{'à modifier' if essai else 'modifiée'} {oid} : {', '.join(fields)}")
            return 0
        if len(args) != 1:
            raise Erreur("usage : ajouter_offres.py <fichier.json | ->  ou  ajouter_offres.py --maj o-12 champ=valeur")
        try:
            text = sys.stdin.read() if args[0] == "-" else Path(args[0]).read_text(encoding="utf-8-sig")
            data = json.loads(text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise Erreur(f"lecture de {args[0]} impossible : {e}") from None
        res = add(data, essai)
        if as_json:
            print(json.dumps({k: res[k] for k in ("ajoutees", "doublons")}, ensure_ascii=False, indent=1))
            return 0
        for what, oid, url in res["ordre"]:
            print(f"{'à ajouter' if essai and what == 'ajoutée' else what} {oid} {url}".rstrip())
        n, k = len(res["ajoutees"]), len(res["doublons"])
        print(f"{n} offre{'s' if n > 1 else ''} {'à ajouter' if essai else 'ajoutée' + ('s' if n > 1 else '')}"
              + (f" ({', '.join(a['id'] for a in res['ajoutees'])})" if n else "")
              + f", {k} doublon{'s' if k > 1 else ''} ignoré{'s' if k > 1 else ''}.")
        return 0
    except VerrouOccupe as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 3
    except Erreur as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
