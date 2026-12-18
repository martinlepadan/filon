"""Where Filon keeps things. The code is in app/, the person's data in one folder of its own.

The data folder is donnees/ next to app/ (ignored by git), or the folder named by FILON_DATA.
Nothing personal is ever written inside app/.

  offres.csv, contacts.csv   written by the veille (through ajouter_offres.py) or « Ajouter une offre », statut updated by the app
  suivi.json                 app-only data: history, notes, next action, pieces, links, requests, answers, journal
  reglages.json              the answers of the first-launch setup: what is searched, where, from when, pay
  profil.md                  the search profile in words, read by the veille, editable in the app
  cv/                        the CV as uploaded, and cv.txt, its text (what the veille reads)
  pieces/                    documents to attach to applications (letters, transcripts)
  brouillons/<id>.md         drafts, written by the veille, edited in the app
  kits/<id>.md               application kits, written by the veille on request
  entretiens/<id>.md         interview preparations, written by the veille on request
  annonces/<id>.txt          the text of an ad as it was read (captured from the browser or pasted), kept if it goes offline
  digests/*.md               veille reports
  gouts.json                 swipes of the sorting pile
  etiquettes.json            tags of each offer, written by the veille
  fiches.json                full summary of each offer, written by the veille
  en_ligne.json              is each offer still online, written by verifier.py
  entreprises.json           companies followed through their public job APIs, and what entreprises.py found there
  alertes.json               desktop notifications already sent
  journal_veille.json        when the veille ran and how it went, written by journal.py
  sauvegardes/<date>/        daily copies of all of the above, made by sauvegarde.py
  <fichier>.illisible-<date> a copy of a data file found unreadable (affinite.load_json): the file itself is then
                             never overwritten until it is fixed or removed
  .verrou                    the lock shared by the app and the veille's scripts (verrou.py)
"""

from __future__ import annotations

import os
from pathlib import Path

APP = Path(__file__).resolve().parent
REPO = APP.parent
STATIC = APP / "static"
DATA = Path(os.environ.get("FILON_DATA") or REPO / "donnees").expanduser().resolve()

OFFRES = DATA / "offres.csv"
CONTACTS = DATA / "contacts.csv"
SUIVI = DATA / "suivi.json"
REGLAGES = DATA / "reglages.json"
PROFIL = DATA / "profil.md"
CV_DIR = DATA / "cv"
PIECES = DATA / "pieces"
DRAFTS = DATA / "brouillons"
DIGESTS = DATA / "digests"
GOUTS = DATA / "gouts.json"
ETIQUETTES = DATA / "etiquettes.json"
FICHES = DATA / "fiches.json"
EN_LIGNE = DATA / "en_ligne.json"
ENTREPRISES = DATA / "entreprises.json"
ANNONCES = DATA / "annonces"
SOURCES = DATA / "sources.md"
ALERTES = DATA / "alertes.json"
JOURNAL = DATA / "journal_veille.json"
SAUVEGARDES = DATA / "sauvegardes"
DOC_DIRS = {"kit": DATA / "kits", "entretien": DATA / "entretiens"}

OFFRES_HEADER = ["id", "date_vue", "structure", "intitule", "lieu", "duree", "date_limite", "url", "note",
                 "statut", "projet_a_mettre_en_avant", "notes"]
CONTACTS_HEADER = ["nom", "priorite", "affiliation", "lieu", "article_recent", "accroche", "page_publique",
                   "statut", "date_contact", "notes", "date_vue"]


def ensure_data() -> None:
    """A fresh clone starts with an empty data folder: create it, and the two CSV files with their header."""
    DATA.mkdir(parents=True, exist_ok=True)
    for path, header in ((OFFRES, OFFRES_HEADER), (CONTACTS, CONTACTS_HEADER)):
        if not path.exists():
            path.write_text(";".join(header) + "\n", encoding="utf-8")
