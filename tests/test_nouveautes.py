"""The document check, reposts, the interview question bank, followed companies and kept ad texts."""

import json
import threading
import unittest

from tests import DATA, aide
from tests.test_api import call

import alerte  # noqa: E402
import banque  # noqa: E402
import controle  # noqa: E402
import entreprises  # noqa: E402
import server  # noqa: E402


class Controle(unittest.TestCase):
    def test_numbers_put_forward(self):
        claimed = [s for s, _ in controle.claimed_numbers(
            "Le 12 mars 2027, à 9 h, j'ai réduit le temps de 40 % sur 2 000 documents en 3 semaines (score 0,81). "
            "Voir [le site](https://ex.org/a/1234) et [résultat à compléter].")]
        self.assertEqual(claimed, ["40 %", "2 000", "0,81"])     # no date, year, hour, small count, link or placeholder

    def test_what_is_not_in_the_sources_is_flagged(self):
        sources = "CV : projet RAG, 2000 décisions, rappel 0,81. Outils : Python, SQL."
        text = "Tu as indexé 2 000 décisions (rappel 0,81) avec Python et Airflow, et gagné 40 %. Signé [Prénom Nom]."
        res = controle.check(text, "kit", sources, {"Python", "SQL"}, server.CANON)
        self.assertEqual(res, {"outils": ["Airflow"], "chiffres": ["40 %"], "a_completer": ["Prénom Nom"]})

    def test_a_preparation_may_name_tools_to_revise(self):
        res = controle.check("Révise Kubernetes et Airflow.", "entretien", "", set(), server.CANON)
        self.assertEqual(res["outils"], [])


class Reposts(unittest.TestCase):
    def item(self, oid, seen, url, notes="", dups=()):
        return {"id": oid, "kind": "offre", "seen": seen, "url": url, "doublons": list(dups)}

    def test_seen_again_weeks_later(self):
        items = [self.item("o-1", "2026-10-01", "https://a.example/1", dups=["o-2"]), self.item("o-2", "2026-11-05", "https://b.example/1", dups=["o-1"])]
        server.reposts(items, {})
        self.assertEqual(items[1]["premiereVue"], "2026-10-01")
        self.assertEqual(items[0]["republiee"]["fois"], 2)
        self.assertEqual(items[0]["republiee"]["sites"], ["a.example", "b.example"])

    def test_the_veille_note_counts_and_a_few_days_do_not(self):
        items = [self.item("o-1", "2026-10-01", "https://a.example/1"), self.item("o-2", "2026-10-01", "https://a.example/2")]
        server.reposts(items, {"o-1": "Aussi publiée sur hellowork (2026-11-20).", "o-2": "Aussi publiée sur x (2026-10-05)."})
        self.assertEqual(items[0]["republiee"]["derniere"], "2026-11-20")
        self.assertIn("hellowork", items[0]["republiee"]["sites"])
        self.assertIsNone(items[1]["republiee"])


class Banque(unittest.TestCase):
    PREP = """# Entretien
## L'équipe
- pas une question ?
## Questions techniques probables
1. **Comment éviter la fuite d'information ?** Notions : validation temporelle.
- Pourquoi un modèle simple ?
## Questions à poser
- Qui utilisera la prévision ?
"""

    def test_questions_of_a_preparation(self):
        self.assertEqual(banque.from_preparation(self.PREP), [
            ("Comment éviter la fuite d'information ?", "Notions : validation temporelle"), ("Pourquoi un modèle simple ?", "")])

    def test_questions_of_a_journal(self):
        self.assertEqual(banque.from_journal("Pourquoi l'énergie? Comment gérer les trous ?"), ["Pourquoi l'énergie ?", "Comment gérer les trous ?"])
        self.assertEqual(banque.from_journal("mon projet\nla validation croisée"), ["mon projet", "la validation croisée"])

    def test_same_question_twice_is_one(self):
        self.assertEqual(banque.key("Présente-toi en deux minutes."), banque.key("présente toi en deux minutes"))


class Fetch:
    """Fake API answers: url -> (status, body)."""
    def __init__(self, answers):
        self.answers = answers

    def __call__(self, url):
        return self.answers.get(url, (404, ""))


ASHBY = {"jobs": [
    {"title": "Stage data scientist", "jobUrl": "https://jobs.ashbyhq.com/alpha/1", "location": "Paris", "employmentType": "Intern"},
    {"title": "Senior engineer", "jobUrl": "https://jobs.ashbyhq.com/alpha/2", "location": "Paris", "employmentType": "FullTime"},
    {"title": "Data intern", "jobUrl": "https://jobs.ashbyhq.com/alpha/3", "location": "Berlin", "employmentType": "Intern"},
    {"title": "Stage NLP", "jobUrl": "https://jobs.example.com/alpha/1", "location": "Paris"},
]}


class Entreprises(unittest.TestCase):
    def setUp(self):
        aide.reset()

    def test_addresses_are_recognised(self):
        for url, want in [("https://jobs.ashbyhq.com/mistral/abc", ("ashby", "mistral")),
                          ("https://job-boards.greenhouse.io/datadog/jobs/1", ("greenhouse", "datadog")),
                          ("https://boards-api.greenhouse.io/v1/boards/datadog/jobs", ("greenhouse", "datadog")),
                          ("https://jobs.lever.co/pixmerle", ("lever", "pixmerle")),
                          ("https://apply.workable.com/huggingface/", ("workable", "huggingface")),
                          ("https://apply.workable.com/j/81B46579FE", None),
                          ("https://careers.smartrecruiters.com/Ubisoft2", ("smartrecruiters", "Ubisoft2")),
                          ("https://www.welcometothejungle.com/fr/companies/x", None)]:
            self.assertEqual(entreprises.detect(url), want, url)

    def test_each_site_is_read_in_one_shape(self):
        lever = [{"text": "Intern ML", "hostedUrl": "https://jobs.lever.co/x/1", "categories": {"location": "Paris", "commitment": "Internship"}, "createdAt": 1765000000000}]
        work = {"jobs": [{"title": "Stage", "url": "https://apply.workable.com/j/1", "city": "Paris", "country": "France", "employment_type": "Internship", "published_on": "2026-12-01"}]}
        smart = {"content": [{"id": "9", "name": "Stagiaire", "company": {"identifier": "Acme"}, "location": {"fullLocation": "Paris, France"}, "typeOfEmployment": {"label": "Internship"}, "releasedDate": "2026-12-01T10:00:00Z"}]}
        self.assertEqual(entreprises.parse("lever", lever)[0]["contrat"], "Internship")
        self.assertEqual(entreprises.parse("workable", work)[0]["lieu"], "Paris, France")
        self.assertEqual(entreprises.parse("smartrecruiters", smart)[0]["url"], "https://jobs.smartrecruiters.com/Acme/9")

    def test_reading_keeps_what_is_searched_and_new(self):
        (DATA / "entreprises.json").write_text(json.dumps({"entreprises": [
            {"nom": "Alpha", "ats": "ashby", "slug": "alpha"}, {"nom": "Gamma", "ats": "lever", "slug": "gamma"}]}))
        fetch = Fetch({"https://api.ashbyhq.com/posting-api/job-board/alpha": (200, json.dumps(ASHBY)),
                       "https://api.lever.co/v0/postings/gamma?mode=json": (503, "")})
        data = entreprises.run(fetch=fetch)
        self.assertEqual(list(data["trouvees"]), ["https://jobs.ashbyhq.com/alpha/1"])   # not senior, not Berlin, not already followed
        self.assertEqual(data["resultats"]["ashby:alpha"], {"offres": 4, "retenues": 2, "erreur": None})
        self.assertEqual(data["resultats"]["lever:gamma"]["erreur"], "HTTP 503")
        # gone from the board before anyone looked: dropped; ignored ones stay
        data["trouvees"]["https://jobs.ashbyhq.com/alpha/9"] = {"titre": "x", "entreprise": "Alpha", "cle": "ashby:alpha", "etat": "nouvelle"}
        data["trouvees"]["https://jobs.ashbyhq.com/alpha/8"] = {"titre": "y", "entreprise": "Alpha", "cle": "ashby:alpha", "etat": "ignoree"}
        server.write_json(entreprises.ENTREPRISES, data)
        data = entreprises.run(fetch=fetch)
        self.assertNotIn("https://jobs.ashbyhq.com/alpha/9", data["trouvees"])
        self.assertIn("https://jobs.ashbyhq.com/alpha/8", data["trouvees"])

    def test_sources_md_lines_are_followed(self):
        (DATA / "sources.md").write_text("## Pages carrière\n- Delta — page carrière : https://delta.example/jobs — Adresse lue : "
                                         "https://boards-api.greenhouse.io/v1/boards/delta/jobs\n- Epsilon — page carrière : https://eps.example\n")
        self.assertEqual([(c["nom"], c["cle"]) for c in entreprises.followed(entreprises.load())], [("Delta", "greenhouse:delta")])

    def test_kind_of_post(self):
        o = {"titre": "Alternance data", "contrat": "", "lieu": "Paris"}
        self.assertFalse(entreprises.wanted(o, {"recherche": "stage", "lieux": ["Paris"]}))
        self.assertTrue(entreprises.wanted(o, {"recherche": "alternance", "lieux": ["Paris"]}))
        self.assertFalse(entreprises.wanted({"titre": "Senior data", "contrat": "", "lieu": "Paris"}, {"recherche": "emploi", "lieux": ["Paris"]}))
        self.assertTrue(entreprises.wanted({"titre": "Stage", "contrat": "", "lieu": "Remote", "distance": True}, {"lieux": ["Paris"], "teletravail": True}))

    def test_found_offers_are_notified_once(self):
        found = {"https://x.example/1": {"etat": "nouvelle", "entreprise": "Alpha", "titre": "Stage"}, "https://x.example/2": {"etat": "ignoree"}}
        alerts = alerte.pending_alerts([], {}, {}, found)
        self.assertEqual([a[0] for a in alerts], ["entreprise:https://x.example/1"])
        self.assertEqual(alerte.pending_alerts([], {"entreprise:https://x.example/1": "2026-12-01"}, {}, found), [])

    def test_found_offer_already_followed_is_not_notified(self):
        found = {"https://x.example/1/": {"etat": "nouvelle", "entreprise": "Alpha", "titre": "Stage"}}
        followed = [{"kind": "offre", "status": "clos", "url": "https://X.example/1#apply"}]
        self.assertEqual(alerte.pending_alerts(followed, {}, {}, found), [])


class NouveautesApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.ThreadingHTTPServer(("127.0.0.1", server.PORT), server.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        aide.reset()

    def test_a_draft_comes_with_what_to_reread(self):
        (DATA / "cv").mkdir()
        (DATA / "cv" / "cv.txt").write_text("Projet RAG : 2000 décisions. Python, SQL.")
        code, res = call("/api/draft/o-1", {"text": "J'ai indexé 2 000 décisions avec Kubernetes, 35 % plus vite. [Prénom Nom]"})
        self.assertEqual(code, 200)
        self.assertEqual(res["controle"], {"outils": ["Kubernetes"], "chiffres": ["35 %"], "a_completer": ["Prénom Nom"]})
        self.assertEqual(call("/api/draft/o-1")[1]["controle"]["chiffres"], ["35 %"])
        # the ad's own figures are fine: 1 200 € is in offres.csv
        self.assertEqual(call("/api/draft/o-1", {"text": "Le stage est payé 1 200 €."})[1]["controle"]["chiffres"], [])

    def test_bank_work_is_kept(self):
        (DATA / "entretiens").mkdir()
        (DATA / "entretiens" / "o-1.md").write_text(Banque.PREP)
        st = call("/api/state")[1]
        q = next(x for x in st["banque"] if x["texte"].startswith("Comment éviter"))
        self.assertEqual(q["sources"][0]["id"], "o-1")
        self.assertEqual(call("/api/banque", {"key": q["key"], "etat": "revoir", "reponse": "Découper dans le temps.", "essai": True})[0], 200)
        code, res = call("/api/banque", {"ajouter": "Pourquoi quatre mois ?"})
        mine = next(x for x in res["banque"] if x["texte"] == "Pourquoi quatre mois ?")
        saved = next(x for x in res["banque"] if x["key"] == q["key"])
        self.assertEqual((saved["etat"], saved["reponse"], saved["essais"]), ("revoir", "Découper dans le temps.", 1))
        self.assertEqual(mine["sources"], [{"type": "perso"}])
        call("/api/banque", {"retirer": mine["key"]})
        self.assertNotIn(mine["key"], [x["key"] for x in call("/api/state")[1]["banque"]])
        self.assertEqual(call("/api/banque", {"key": q["key"], "etat": "parfaite"})[0], 400)
        self.assertEqual(call("/api/banque", {"key": "../x"})[0], 400)

    def test_an_offer_added_from_the_browser_keeps_its_text(self):
        code, res = call("/api/offre", {"intitule": "Stage ML", "structure": "Gamma", "url": "https://gamma.example/1",
                                        "texte_annonce": "Le texte complet de l'annonce.", "origine": "capture"})
        self.assertEqual(code, 200)
        self.assertEqual((DATA / "annonces" / f"{res['id']}.txt").read_text().strip(), "Le texte complet de l'annonce.")
        self.assertTrue(next(i for i in res["items"] if i["id"] == res["id"])["remarks"].endswith("Ajoutée depuis le navigateur."))
        self.assertEqual(call(f"/api/annonce/{res['id']}")[1]["text"].strip(), "Le texte complet de l'annonce.")
        self.assertIn("o-1", call("/api/annonce/o-1", {"texte": "Texte gardé."})[1]["annonces"])
        self.assertEqual(call("/api/annonce/o-99", {"texte": "x"})[0], 404)
        self.assertEqual(call("/api/annonce/o-1", {"texte": "  "})[0], 400)

    def test_companies_from_the_app(self):
        code, res = call("/api/entreprises", {"ajouter": "https://jobs.lever.co/gamma", "nom": "Gamma"})
        self.assertEqual(code, 200)
        self.assertEqual([c["cle"] for c in res["entreprises"]["suivies"]], ["lever:gamma"])
        self.assertEqual(call("/api/entreprises", {"ajouter": "https://example.org/jobs"})[0], 400)
        data = entreprises.load()
        data["trouvees"]["https://jobs.lever.co/gamma/1"] = {"titre": "Stage", "entreprise": "Gamma", "cle": "lever:gamma", "etat": "nouvelle"}
        server.write_json(entreprises.ENTREPRISES, data)
        self.assertEqual(call("/api/entreprises", {"trouvee": "https://jobs.lever.co/gamma/1", "etat": "ignoree"})[1]
                         ["entreprises"]["trouvees"]["https://jobs.lever.co/gamma/1"]["etat"], "ignoree")
        call("/api/offre", {"intitule": "Stage", "structure": "Gamma", "url": "https://jobs.lever.co/gamma/1", "origine": "entreprises"})
        self.assertEqual(entreprises.load()["trouvees"]["https://jobs.lever.co/gamma/1"]["etat"], "ajoutee")
        self.assertEqual(call("/api/entreprises", {"retirer": "lever:gamma"})[1]["entreprises"]["suivies"], [])
