"""Shared fixtures: a fresh data folder with two offers and the settings of a 4-month internship."""

import json
import shutil
import socketserver

from tests import DATA

# The test servers run serve_forever(): it checks for shutdown() every 0.5 s by default, so each
# class that stops a server lost up to half a second. 0.05 s is plenty on a local socket.
socketserver.BaseServer.serve_forever.__defaults__ = (0.05,)

OFFRES = """id;date_vue;structure;intitule;lieu;duree;date_limite;url;note;statut;projet_a_mettre_en_avant;notes
1;2026-12-01;Alpha Lab (Paris);Stage NLP;Paris;6 mois;2027-01-15;https://jobs.example.com/alpha/1;5;nouvelle;Projet RAG;Éthique ✅ : rien de notable. 1 200 €/mois brut. BLOQUANT : 6 mois.
2;2026-12-02;Beta SAS;Stage data engineer;Lyon;4 mois;;https://jobs.example.com/beta/2;3;à faire;;Rémunération inconnue. Début en mars 2027.
"""
CONTACTS = "nom;priorite;affiliation;lieu;article_recent;accroche;page_publique;statut;date_contact;notes;date_vue\n"

REGLAGES = {
    "configure_le": "2026-12-01", "recherche": "stage",
    "formation": {"ecole": "École", "niveau": "2e année", "fin_etudes": False},
    "periode": {"debut": "2027-05", "fin": "2027-08", "duree_mois": 4, "souplesse": ""},
    "lieux": ["Paris", "Rennes"], "teletravail": True, "etranger": False,
    "remuneration_min": 1000, "loyers": {"Paris": 800},
}


def reset(reglages=True) -> None:
    """Empty the test data folder and write the two offers (and the settings)."""
    for p in DATA.iterdir():
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    (DATA / "offres.csv").write_text(OFFRES, encoding="utf-8")
    (DATA / "contacts.csv").write_text(CONTACTS, encoding="utf-8")
    if reglages:
        (DATA / "reglages.json").write_text(json.dumps(REGLAGES), encoding="utf-8")
    import sauvegarde
    sauvegarde._done = None
