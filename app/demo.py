#!/usr/bin/env python3
"""Fill a data folder with a fictional search, to try Filon (and to take the README screenshots).

Every structure, offer and link below is invented; the links point to example.org.

  FILON_DATA=/tmp/filon-demo python3 app/demo.py
  FILON_DATA=/tmp/filon-demo VEILLE_PORT=8788 python3 app/server.py

It refuses to write into a folder that already holds offers: the demo never touches real data.
"""

from __future__ import annotations

import csv
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import banque  # noqa: E402
from affinite import write_json  # noqa: E402
from chemins import (ANNONCES, CONTACTS, CONTACTS_HEADER, CV_DIR, DATA, DIGESTS, DOC_DIRS, DRAFTS, EN_LIGNE,  # noqa: E402
                     ENTREPRISES, ETIQUETTES, FICHES, GOUTS, JOURNAL, OFFRES, OFFRES_HEADER, PROFIL, REGLAGES, SUIVI)

TODAY = date.today()


def day(n: int) -> str:
    return (TODAY + timedelta(days=n)).isoformat()


def stamp(n: int, hour: str = "09:12:00") -> str:
    return f"{day(n)}T{hour}"


URL = "https://example.org/offres/{}"

# id, seen (days ago), structure, title, place, duration, deadline (days), score, CSV status, project, notes
OFFERS = [
    (1, 2, "Quillon Labs (Lyon)", "Stage NLP : évaluation de modèles de langue", "Lyon", "6 mois", 5, 5, "nouvelle",
     "Projet RAG sur des textes juridiques", "Éthique ✅ : outils de recherche documentaire pour des bibliothèques. 1 400 €/mois. Durée à négocier."),
    (2, 26, "Datacolline (Toulouse)", "Stage data engineer : pipelines de données ouvertes", "Toulouse", "4 mois", None, 4, "à faire",
     "Projet d'ETL sur les données de transport", "Éthique ✅ : données publiques pour les collectivités. Rémunération inconnue."),
    (3, 12, "Brumeval (Nantes)", "Stage vision : détection de défauts sur des pièces", "Nantes", "4 à 6 mois", 12, 4, "envoyé",
     "Projet de classification d'images", "Éthique ✅ : contrôle qualité industriel. 1 200 €/mois."),
    (4, 20, "Orvalia (Lyon)", "Stage ML : prévision de consommation électrique", "Lyon", "4 mois", None, 4, "en discussion",
     "Projet de séries temporelles", "Éthique ✅ : réseau de chaleur municipal. 1 300 €/mois."),
    (5, 1, "Pixmerle (télétravail)", "Stage MLOps : déploiement de modèles", "Télétravail", "5 mois", 20, 3, "nouvelle",
     "Projet Docker et CI", "Éthique ⚠ à vérifier : clients non publiés. 1 100 €/mois. Durée à négocier."),
    (6, 70, "Atelier Fenouil (Toulouse)", "Stage data analyst", "Toulouse", "4 mois", None, 2, "nouvelle",
     "", "Éthique ✅ : coopérative agricole. 800 €/mois."),
    (7, 1, "Institut Sorbier (laboratoire public, Lyon)", "Stage recherche : apprentissage frugal", "Lyon", "4 mois", 30, 5, "nouvelle",
     "Projet RAG sur des textes juridiques", "Éthique ✅ : recherche publique. Gratification légale, environ 650 €/mois."),
    (8, 25, "Quillon Labs (Lyon)", "Stage agents LLM : outils pour la recherche documentaire", "Lyon", "4 mois", None, 4, "relancé",
     "Projet RAG sur des textes juridiques", "Éthique ✅ : même équipe que l'offre de NLP. 1 400 €/mois."),
    (9, 40, "Vélandre Santé (Nantes)", "Stage NLP : comptes rendus médicaux", "Nantes", "6 mois", None, 3, "refus",
     "", "Éthique ✅ : hôpitaux publics. 1 100 €/mois."),
    (10, 0, "Datacolline (Toulouse)", "Stage data engineer : pipelines de données ouvertes (H/F)", "Toulouse", "4 mois", None, 4, "nouvelle",
     "Projet d'ETL sur les données de transport", "Éthique ✅ : données publiques. Rémunération inconnue."),
    (11, 4, "Marbrelune Systèmes (Toulouse)", "Stage vision embarquée sur drones", "Toulouse", "6 mois", None, 3, "nouvelle",
     "Projet de classification d'images", "Éthique ⛔ : drones militaires, secteur exclu. 1 500 €/mois. Durée à négocier."),
    (12, 9, "Ciboulette Analytics (Lyon)", "Stage data science : ciblage marketing", "Lyon", "4 mois", None, 3, "écartée",
     "", "Éthique ⚠ : publicité ciblée. 1 000 €/mois."),
    (13, 0, "Grésille Énergie (Nantes)", "Stage data : maintenance prédictive d'éoliennes", "Nantes", "4 mois", None, None, "nouvelle",
     "", "Rémunération : 1 250 € par mois. Ajoutée depuis le navigateur."),
]

FICHES_DATA = {
    1: dict(en_bref="Une petite équipe qui évalue des modèles de langue pour la recherche documentaire. Le stage construit un banc d'évaluation en français.",
            missions=["Construire un jeu de questions-réponses en français", "Mesurer la fidélité des réponses aux sources", "Comparer trois modèles ouverts"],
            profil=["Python", "Bases de NLP", "Goût pour la mesure rigoureuse"], stack=["Python", "PyTorch", "Hugging Face", "SQL"],
            equipe="4 ingénieurs et une chercheuse", debut="mai 2027", duree="6 mois, durée à discuter", remuneration="1 400 € par mois",
            lieu="Lyon, 2 jours de télétravail", niveau="Bac+4 ou M1 possible", langue="français, anglais technique",
            candidature="CV et quelques lignes sur un projet", avantages="Tickets restaurant, matériel fourni", bloquants=["6 mois demandés"]),
    2: dict(en_bref="Des pipelines pour publier des données de transport ouvertes. Beaucoup de vrai code, peu de tableaux de bord.",
            missions=["Écrire des pipelines d'ingestion", "Tester la qualité des données", "Documenter les jeux publiés"],
            profil=["Python", "SQL", "Git"], stack=["Python", "SQL", "Airflow", "Docker", "Git"], equipe="Équipe data de 6 personnes",
            debut="avril ou mai 2027", duree="4 mois", remuneration="non indiqué", lieu="Toulouse", niveau="M1",
            langue="français", candidature="CV seul", avantages="Horaires souples", bloquants=["Rémunération non indiquée"]),
    3: dict(en_bref="Détecter des défauts sur des photos de pièces usinées, avec peu d'exemples annotés.",
            missions=["Entraîner un modèle de détection", "Mesurer les faux négatifs", "Présenter les résultats à l'atelier"],
            profil=["Vision par ordinateur", "PyTorch"], stack=["Python", "PyTorch", "OpenCV", "Linux"], equipe="R&D, 3 personnes",
            debut="mai 2027", duree="4 à 6 mois", remuneration="1 200 € par mois", lieu="Nantes", niveau="M1 ou M2",
            langue="français", candidature="CV et lettre courte", avantages="Prime de fin de stage", bloquants=[]),
    4: dict(en_bref="Prévoir la consommation d'un réseau de chaleur heure par heure, pour mieux piloter la production.",
            missions=["Nettoyer quatre ans de mesures", "Comparer des modèles de séries temporelles", "Mettre la prévision en production"],
            profil=["Statistiques", "Python"], stack=["Python", "pandas", "scikit-learn", "SQL", "Docker"], equipe="Service énergie, 5 personnes",
            debut="mai 2027", duree="4 mois", remuneration="1 300 € par mois", lieu="Lyon", niveau="Bac+4",
            langue="français", candidature="CV, entretien technique", avantages="Transports remboursés à 75 %", bloquants=[]),
    5: dict(en_bref="Mettre en production des modèles pour plusieurs clients, en télétravail complet.",
            missions=["Automatiser les déploiements", "Surveiller les modèles en production"], profil=["Docker", "CI"],
            stack=["Python", "Docker", "Kubernetes", "MLflow", "Cloud"], equipe="non indiqué", debut="juin 2027", duree="5 mois",
            remuneration="1 100 € par mois", lieu="Télétravail complet", niveau="M1", langue="anglais",
            candidature="Formulaire en ligne", avantages="non indiqué", bloquants=["5 mois demandés", "Clients non publiés"]),
    7: dict(en_bref="Réduire le coût d'entraînement de petits modèles de langue, dans une équipe de recherche publique.",
            missions=["Reproduire une méthode de distillation", "Mesurer l'énergie consommée", "Rédiger un rapport"],
            profil=["Python", "PyTorch", "Lecture d'articles en anglais"], stack=["Python", "PyTorch", "Calcul GPU", "Git"],
            equipe="Équipe de recherche de 12 personnes", debut="mai 2027", duree="4 mois", remuneration="gratification légale, environ 650 € par mois",
            lieu="Lyon", niveau="M1 accepté", langue="anglais", candidature="CV et relevé de notes", avantages="Restaurant administratif",
            bloquants=["Gratification sous le minimum"]),
    8: dict(en_bref="Des agents qui cherchent et citent des documents pour des bibliothécaires.",
            missions=["Concevoir les outils de l'agent", "Évaluer les réponses sur des cas réels"], profil=["Python", "LLM"],
            stack=["Python", "Hugging Face", "Agents LLM", "SQL"], equipe="Même équipe que l'offre de NLP", debut="mai 2027",
            duree="4 mois", remuneration="1 400 € par mois", lieu="Lyon", niveau="M1", langue="français",
            candidature="CV", avantages="Tickets restaurant", bloquants=[]),
}

TAGS = {1: ("nlp", "startup", "ingenierie", "tech-logiciel"), 2: ("data-engineering", "startup", "ingenierie", "tech-logiciel"),
        3: ("vision", "grand-groupe", "ingenierie", "industrie"), 4: ("series-temporelles", "grand-groupe", "ingenierie", "energie"),
        5: ("mlops", "startup", "ingenierie", "conseil-data"), 6: ("data-science", "startup", "analyse", "agriculture"),
        7: ("nlp", "academique", "recherche", "recherche-publique"), 8: ("llm", "startup", "ingenierie", "tech-logiciel"),
        9: ("nlp", "grand-groupe", "ingenierie", "sante"), 10: ("data-engineering", "startup", "ingenierie", "tech-logiciel"),
        11: ("vision", "grand-groupe", "ingenierie", "defense"), 12: ("data-science", "startup", "analyse", "publicite")}

CV = """Élève ingénieur en 4e année, option science des données. Disponible de mai à août 2027.

Projets
- RAG sur des textes juridiques : 2 000 décisions indexées, rappel à 5 documents de 0,81, interface de recherche pour l'équipe.
- Séries temporelles : prévision de la fréquentation d'une piscine municipale, erreur divisée par deux par rapport à la saison précédente.
- ETL sur les données de transport : chargement quotidien de 12 jeux ouverts dans PostgreSQL.
- Classification d'images de feuilles malades avec PyTorch.

Outils : Python, pandas, SQL, PostgreSQL, Git, Linux, PyTorch, Hugging Face, Docker (projet scolaire).
Langues : français, anglais B2.
"""

KIT_O2 = """# Kit : Datacolline, pipelines de données ouvertes

## Pourquoi toi
Ton ETL sur les données de transport charge déjà 12 jeux ouverts chaque jour : c'est le cœur du stage. Tu as aussi utilisé Airflow pour l'orchestrer, et réduit le temps de chargement de 40 %.

## Projet à présenter
L'ETL sur les données de transport : les sources, les tests de qualité, ce qui casse quand un jeu change de format.

## CV : lignes à adapter
Mets en avant Python, SQL et Git, cités dans l'annonce.

## Points bloquants et comment les aborder
La rémunération n'est pas indiquée : la question est posée, attends la réponse avant de candidater.
"""

ANNONCE_13 = """Grésille Énergie, Nantes. Stage data : maintenance prédictive d'éoliennes (4 mois, à partir de mai 2027).

Notre équipe exploite 40 éoliennes dans l'Ouest. Tu analyseras les mesures des capteurs (vibrations, températures) pour prévoir les pannes des boîtes de vitesses.

Missions
- Nettoyer trois ans de données de capteurs
- Tester des modèles de détection d'anomalies
- Présenter un tableau de bord aux techniciens de maintenance

Profil : Python, pandas, goût pour le terrain. Anglais lu.
Gratification : 1 250 € par mois. Candidature : CV et quelques lignes de motivation.
"""

TROUVEES = [
    ("Pixmerle", "pixmerle", "Stage data scientist : recommandation de contenus", "Lyon", "Intern", 2),
    ("Pixmerle", "pixmerle", "Stage MLOps : surveillance des modèles", "Télétravail", "Intern", 9),
    ("Orvalia", "orvalia", "Stage data analyst : réseau de chaleur", "Lyon", "Stage", 5),
]

DIGEST = f"""# Veille du {day(-3)}

## À faire cette semaine
- **Orvalia** : entretien technique {day(2)}. Préparation prête dans la fiche.
- **Quillon Labs** : date limite de l'offre de NLP le {day(5)}.

## Nouvelles offres

| Note | Affinité | Éthique | Structure | Intitulé | Lieu | Durée | Rémunération | Date limite |
|---|---|---|---|---|---|---|---|---|
| 5 | 74 % | ✅ | Quillon Labs | Stage NLP : évaluation de modèles de langue | Lyon | 6 mois | 1 400 € | {day(5)} |
| 3 | 🧭 | ⛔ | Marbrelune Systèmes | Stage vision embarquée sur drones | Toulouse | 6 mois | 1 500 € | — |
| 2 | 41 % | ✅ | Atelier Fenouil | Stage data analyst | Toulouse | 4 mois | 800 € | — |

**Marbrelune Systèmes** ⛔ : drones militaires, secteur que tu as exclu. Gardée pour information, sans brouillon.

## Goûts appris
Ce que tu gardes au tri penche vers le NLP et l'ingénierie des données ; les refus portent surtout sur la durée, pas sur le sujet.

## Pages carrière
| Source | Statut | Offres pertinentes |
|---|---|---|
| Quillon Labs | offres lues | 1 |
| Datacolline | offres lues | 1 (déjà connue, notée en doublon) |
| Brumeval | aucune offre | 0 |

## Brouillons rédigés
- `brouillons/o-1.md`
"""

KIT = """# Entretien chez Orvalia

## L'équipe et le produit
Le service énergie pilote un réseau de chaleur municipal ; la prévision sert à démarrer les chaudières au bon moment.

## Questions techniques probables
1. Comment valider un modèle de séries temporelles sans fuite d'information ?
2. Que faire des trous dans quatre ans de mesures ?
3. Pourquoi un modèle simple peut battre un réseau de neurones ici ?

## Ton parcours en deux minutes
Ta formation, puis le projet de séries temporelles : le problème, ce que tu as mesuré, [résultat à compléter].

## Questions à poser
- Qui utilisera la prévision au quotidien ?
- Comment la mettez-vous en production aujourd'hui ?
"""

DRAFT = """Objet : Stage d'évaluation de modèles de langue (mai à août 2027)

Bonjour,

Votre offre sur l'évaluation de modèles de langue m'intéresse : mesurer la fidélité des réponses aux sources est exactement le point qui m'a occupé dans mon projet de RAG sur des textes juridiques.

[Deux phrases sur le projet, avec ses vrais chiffres.]

Je cherche un stage de 4 mois, de mai à août 2027. L'offre parle de 6 mois : la durée est-elle discutable ?

Bien à vous,
[Prénom Nom]
"""


def main() -> int:
    if OFFRES.exists() and len(OFFRES.read_text(encoding="utf-8").splitlines()) > 1:
        raise SystemExit(f"{DATA} contient déjà des offres : la démo n'écrit que dans un dossier vide (FILON_DATA=/tmp/filon-demo).")
    for folder in (DATA, DRAFTS, DIGESTS, ANNONCES, CV_DIR, *DOC_DIRS.values()):
        folder.mkdir(parents=True, exist_ok=True)

    with OFFRES.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";", lineterminator="\n")
        w.writerow(OFFRES_HEADER)
        for oid, seen, org, title, place, dur, limit, score, status, project, notes in OFFERS:
            url = URL.format(f"{oid}-repost" if oid == 10 else (2 if oid == 2 else oid))
            w.writerow([oid, day(-seen), org, title, place, dur, day(limit) if limit is not None else "", url, score, status, project, notes])
    CONTACTS.write_text(";".join(CONTACTS_HEADER) + "\n", encoding="utf-8")

    write_json(REGLAGES, {
        "version": 1, "configure_le": day(-30), "recherche": "stage",
        "formation": {"ecole": "École d'ingénieurs", "niveau": "4e année", "fin_etudes": False},
        "periode": {"debut": "2027-05", "fin": "2027-08", "duree_mois": 4, "souplesse": "Un début mi-avril est possible."},
        "lieux": ["Lyon", "Toulouse", "Nantes"], "teletravail": True, "etranger": False, "remuneration_min": 1000,
        "loyers": {"Lyon": 550, "Toulouse": 480, "Nantes": 500},
        "domaines": ["NLP et modèles de langue", "Data engineering", "Vision par ordinateur"],
        "structures": ["Startups et scale-ups", "Labos académiques"], "exclusions": ["Armement", "Publicité ciblée"],
        "langues": "français, anglais B2", "points_forts": "Projets menés de bout en bout", "points_faibles": "",
        "dossier_pieces": "", "veille_horaires": "lun. et jeu. 9 h",
    })
    PROFIL.write_text("# Profil de recherche\n\nProfil de démonstration : modifie-le librement.\n", encoding="utf-8")

    fiches = {**FICHES_DATA, 10: FICHES_DATA[2]}     # the repost reads like the original
    write_json(FICHES, {"offres": {f"o-{k}": {"lue_le": day(-2), "source": URL.format(k), "lisible": True, "toujours_ouverte": True, **v}
                                   for k, v in fiches.items()}})
    write_json(ETIQUETTES, {"_vocabulaire": {}, "offres": {f"o-{k}": {"domaine": [d], "structure": s, "nature": n, "secteur": c}
                                                          for k, (d, s, n, c) in TAGS.items()}})
    write_json(GOUTS, {"exploration": 0.25, "swipes": {
        "o-2": {"choice": "coeur", "reasons": ["sujet"], "date": day(-6), "explore": False},
        "o-3": {"choice": "oui", "reasons": ["sujet"], "date": day(-12), "explore": False},
        "o-4": {"choice": "oui", "reasons": ["secteur"], "date": day(-20), "explore": False},
        "o-8": {"choice": "coeur", "reasons": ["sujet", "structure"], "date": day(-25), "explore": False},
        "o-9": {"choice": "oui", "reasons": [], "date": day(-40), "explore": False},
        "o-12": {"choice": "non", "reasons": ["secteur", "ethique"], "date": day(-9), "explore": False, "closed": True},
    }})
    write_json(SUIVI, {
        "last_visit": stamp(-1, "18:30:00"),
        "skills": {"Python": "ok", "SQL": "ok", "Git": "ok", "pandas": "ok", "PyTorch": "travail", "Docker": "travail"},
        "banque": {
            "perso": [{"texte": "Pourquoi un stage de quatre mois seulement ?", "date": day(-10)}],
            "etats": {
                banque.key("Présente-toi en deux minutes."): {"etat": "prete", "date": day(-6), "essais": 3,
                    "reponse": "École, option données ; le projet RAG (2 000 décisions, rappel 0,81) ; ce que je cherche : un stage où l'on mesure."},
                banque.key("Comment valider un modèle de séries temporelles sans fuite d'information ?"): {"etat": "revoir", "date": day(-2), "essais": 1,
                    "reponse": "Découpage dans le temps, jamais au hasard. Je bloque encore sur la validation glissante."},
                banque.key("Différence entre précision et rappel sur des classes rares."): {"etat": "revoir", "date": day(-20), "essais": 1},
            },
        },
        "items": {
            "o-2": {"questions": {"paie": {"etat": "posee", "date": day(-4)}},
                    "nextAction": {"date": day(3), "label": "Relancer la question"},
                    "history": [{"date": day(-5), "text": "Passé en « À faire »"}], "demandes": {"kit": stamp(-5)}},
            "o-3": {"history": [{"date": day(-6), "text": "Candidature envoyée"}], "nextAction": {"date": day(4), "label": "Relancer"},
                    "pieces": ["cv/cv.pdf"]},
            "o-4": {"history": [{"date": day(-15), "text": "Candidature envoyée"}, {"date": day(-4), "text": "Réponse reçue"}],
                    "nextAction": {"date": day(2), "label": "Entretien technique"}, "demandes": {"entretien": stamp(-4)},
                    "notes": "Premier appel avec la responsable du service : sujet confirmé, début en mai possible.",
                    "journal": [{"date": day(-4), "questions": "Pourquoi l'énergie ? Comment gérerais-tu quatre ans de mesures avec des trous ?",
                                 "coince": "", "ressenti": "Appel court et cordial, entretien technique proposé."}]},
            "o-8": {"history": [{"date": day(-20), "text": "Candidature envoyée"}, {"date": day(-8), "text": "Relance envoyée"}],
                    "nextAction": {"date": day(-1), "label": "Clore si toujours sans réponse"}},
            "o-9": {"closeReason": "refus", "history": [{"date": day(-35), "text": "Candidature envoyée"}, {"date": day(-21), "text": "Clos : refus"}],
                    "journal": [{"date": day(-24), "questions": "Différence entre précision et rappel sur des classes rares.",
                                 "coince": "Expliquer simplement comment j'avais validé mon modèle.", "ressenti": "Bon échange, trop long sur le projet."}]},
            "o-12": {"closeReason": "écartée", "history": [{"date": day(-9), "text": "Écartée au tri", "auto": "tri"}]},
        },
    })
    write_json(EN_LIGNE, {"verifie_le": stamp(-1, "09:40:00"), "offres": {
        f"o-{k}": {"etat": "en_ligne", "detail": "page lue", "verifie_le": stamp(-1, "09:40:00")} for k in (1, 2, 3, 4, 5, 7, 8)}})
    write_json(JOURNAL, {"passages": [
        {"tache": t, "debut": stamp(-n, "09:00:00"), "fin": stamp(-n, "09:24:00"), "statut": "ok", "nouvelles": k, "erreurs": []}
        for t, n, k in (("complete", 6, 4), ("express", 5, 1), ("express", 4, 0), ("complete", 3, 3), ("express", 1, 1))]})
    (DIGESTS / f"veille_{day(-3)}.md").write_text(DIGEST, encoding="utf-8")
    (DRAFTS / "o-1.md").write_text(DRAFT, encoding="utf-8")
    (DOC_DIRS["entretien"] / "o-4.md").write_text(KIT, encoding="utf-8")
    (DOC_DIRS["kit"] / "o-2.md").write_text(KIT_O2, encoding="utf-8")
    (ANNONCES / "o-13.txt").write_text(ANNONCE_13, encoding="utf-8")
    (CV_DIR / "cv.txt").write_text(CV, encoding="utf-8")
    write_json(ENTREPRISES, {
        "entreprises": [{"nom": "Pixmerle", "ats": "lever", "slug": "pixmerle", "ajoutee_le": day(-20)},
                        {"nom": "Orvalia", "ats": "ashby", "slug": "orvalia", "ajoutee_le": day(-15)}],
        "verifie_le": stamp(-1, "09:05:00"),
        "resultats": {"lever:pixmerle": {"offres": 14, "retenues": 2, "erreur": None}, "ashby:orvalia": {"offres": 6, "retenues": 1, "erreur": None}},
        "trouvees": {f"https://example.org/entreprises/{slug}/{n}": {
            "titre": titre, "entreprise": nom, "cle": f"{'lever' if slug == 'pixmerle' else 'ashby'}:{slug}", "lieu": lieu, "contrat": contrat,
            "publiee": day(-age), "vue_le": day(-1), "etat": "nouvelle"} for n, (nom, slug, titre, lieu, contrat, age) in enumerate(TROUVEES)},
    })
    print(f"Démo prête dans {DATA} ({len(OFFERS)} offres fictives). Lance : FILON_DATA={DATA} python3 app/server.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
