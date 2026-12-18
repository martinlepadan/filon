"""Followed companies: every career site read without a network (fake answers), sources.md, the zone, states."""

import json
import unittest
from unittest import mock

from tests import DATA, aide

import entreprises  # noqa: E402

SETTINGS = {"recherche": "stage", "lieux": ["Paris", "Rennes", "Bretagne", "Montpellier"], "teletravail": True, "etranger": False}

TEAMTAILOR = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><title>Acme</title>
<item><title>Stage Data Scientist</title><description>&lt;p&gt;x&lt;/p&gt;</description>
<pubDate>Fri, 18 Dec 2026 11:12:43 +0100</pubDate><link>https://acme.teamtailor.com/jobs/1-stage-data</link>
<remoteStatus>hybrid</remoteStatus>
<tt:locations><tt:location><tt:name>Acme Rennes</tt:name><tt:city>Cesson-Sévigné</tt:city><tt:country>France</tt:country></tt:location></tt:locations>
</item>
<item><title>Account Executive</title><pubDate>bad date</pubDate><link>https://acme.teamtailor.com/jobs/2-ae</link>
<remoteStatus>fully</remoteStatus></item>
</channel></rss>"""

WELCOMEKIT = """<html><body><ul>
<li class="jobs-list-item" data-office="1">
<a class="jobs-list-item-link" href="/jobs/ml-engineer-stage_paris"><h3 class="jobs-list-item-title">
ML Engineer (H/F) - Stage
</h3><ul class="jobs-list-item-details">
<li class="jobs-list-item-contract-type"><i class="icon"></i>
Stage
</li>
<li class="jobs-list-item-office"><i class="icon"></i>
Paris
</li></ul></a></li>
<li class="jobs-list-item" data-office="1">
<a class="jobs-list-item-link" href="/jobs/senior-ds_paris"><h3 class="jobs-list-item-title">Senior Data Scientist &amp; Lead</h3>
<ul><li class="jobs-list-item-contract-type">CDI</li><li class="jobs-list-item-office">Paris</li></ul></a></li>
</ul></body></html>"""

RECRUITEE = {"offers": [
    {"title": "Data Intern", "careers_url": "https://acme.recruitee.com/o/data-intern", "location": "Paris, Île-de-France, France",
     "employment_type_code": "internship", "published_at": "2026-12-15 10:26:39 UTC", "remote": False},
    {"title": "Branch Manager", "careers_url": "https://acme.recruitee.com/o/bm", "city": "Lyon", "country": "France",
     "employment_type_code": "fulltime_permanent", "published_at": "2026-12-01 10:00:00 UTC"},
]}

WD_FACETS = [
    {"facetParameter": "workerSubType", "descriptor": "Job Type", "values": [
        {"descriptor": "Regular", "id": "reg", "count": 100}, {"descriptor": "Trainee / Student (Fixed Term)", "id": "trn", "count": 30},
        {"descriptor": "Apprentice (Fixed Term)", "id": "app", "count": 10}]},
    {"facetParameter": "locationMainGroup", "values": [
        {"facetParameter": "locationCountry", "values": [{"descriptor": "France", "id": "fr-id", "count": 50},
                                                         {"descriptor": "Germany", "id": "de-id", "count": 50}]}]},
]


def wd_page(titles, total=None):
    return {"total": total if total is not None else len(titles), "facets": WD_FACETS,
            "jobPostings": [{"title": t, "externalPath": f"/job/Paris/{t.replace(' ', '-')}_R{i}", "locationsText": loc,
                             "postedOn": "Posted Today"} for i, (t, loc) in enumerate(titles)]}


class Fake:
    """url[, json body] -> (status, body); remembers every call."""
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, url, payload=None):
        self.calls.append((url, payload))
        a = self.answers.get(url, (404, ""))
        return a(payload) if callable(a) else a


class Detect(unittest.TestCase):
    def test_new_sites(self):
        for url, want in [
            ("https://acme.teamtailor.com/jobs.rss", ("teamtailor", "acme")),
            ("https://wiremind.welcomekit.co", ("welcomekit", "wiremind")),
            ("https://bunq.recruitee.com/api/offers/", ("recruitee", "bunq")),
            ("https://acme.wd3.myworkdayjobs.com/Careers", ("workday", "acme.wd3/Careers")),
            ("https://acme.wd3.myworkdayjobs.com/fr-FR/Careers/job/x", ("workday", "acme.wd3/Careers")),
            ("https://acme.wd3.myworkdayjobs.com/wday/cxs/acme/Careers/jobs", ("workday", "acme.wd3/Careers")),
            ("https://jobs.eu.lever.co/acme", ("lever_eu", "acme")),
            ("https://jobs.lever.co/acme", ("lever", "acme")),
            ("https://boards.greenhouse.io/embed/job_board?for=dataiku", ("greenhouse", "dataiku")),
            ("https://www.welcomekit.co", None),
        ]:
            self.assertEqual(entreprises.detect(url), want, url)

    def test_api_addresses(self):
        self.assertEqual(entreprises.api_url("workday", "acme.wd3/Careers"), "https://acme.wd3.myworkdayjobs.com/wday/cxs/acme/Careers/jobs")
        self.assertEqual(entreprises.api_url("lever_eu", "acme"), "https://api.eu.lever.co/v0/postings/acme?mode=json")
        self.assertEqual(entreprises.board_url("workday", "acme.wd3/Careers"), "https://acme.wd3.myworkdayjobs.com/Careers")

    def test_board_found_in_raw_html(self):
        page = ('<script src="https://cdn.example/x.js"></script><iframe src="https://jobs.ashbyhq.com/alan/embed?x=1"></iframe>'
                '<a href="//job-boards.greenhouse.io/dataiku">jobs</a><a href="https://jobs.ashbyhq.com/alan">again</a>')
        self.assertEqual(entreprises.scan_html(page), [("ashby", "alan"), ("greenhouse", "dataiku")])


class Parse(unittest.TestCase):
    def test_teamtailor_rss(self):
        out = entreprises.parse("teamtailor", TEAMTAILOR, "acme")
        self.assertEqual(out[0], {"titre": "Stage Data Scientist", "url": "https://acme.teamtailor.com/jobs/1-stage-data",
                                  "lieu": "Cesson-Sévigné, France", "contrat": "", "publiee": "2026-12-18", "distance": False})
        self.assertEqual((out[1]["publiee"], out[1]["distance"], out[1]["lieu"]), ("", True, ""))

    def test_teamtailor_refuses_entities(self):
        bomb = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel><item><title>&a;</title></item></channel></rss>'
        self.assertEqual(entreprises.read({"ats": "teamtailor", "slug": "x"}, lambda u, p=None: (200, bomb), SETTINGS),
                         ([], "réponse illisible", None))

    def test_welcomekit_html(self):
        out = entreprises.parse("welcomekit", WELCOMEKIT, "acme")
        self.assertEqual(out[0], {"titre": "ML Engineer (H/F) - Stage", "url": "https://acme.welcomekit.co/jobs/ml-engineer-stage_paris",
                                  "lieu": "Paris", "contrat": "Stage", "publiee": "", "distance": False})
        self.assertEqual(out[1]["titre"], "Senior Data Scientist & Lead")

    def test_recruitee_json(self):
        out = entreprises.parse("recruitee", RECRUITEE, "acme")
        self.assertEqual([(o["titre"], o["lieu"], o["contrat"], o["publiee"]) for o in out],
                         [("Data Intern", "Paris, Île-de-France, France", "internship", "2026-12-15"),
                          ("Branch Manager", "Lyon, France", "fulltime permanent", "2026-12-01")])

    def test_workday_postings(self):
        out = entreprises.parse("workday", {**wd_page([("Stage IA", "Toulouse Area")]), "_contrat": "Trainee"}, "acme.wd3/Careers")
        self.assertEqual(out[0]["url"], "https://acme.wd3.myworkdayjobs.com/Careers/job/Paris/Stage-IA_R0")
        self.assertEqual((out[0]["lieu"], out[0]["contrat"]), ("Toulouse Area", "Trainee"))
        self.assertEqual(len(out[0]["publiee"]), 10)


class Workday(unittest.TestCase):
    API = "https://acme.wd3.myworkdayjobs.com/wday/cxs/acme/Careers/jobs"

    def setUp(self):
        p = mock.patch.object(entreprises, "WD_SPACING", 0)
        p.start()
        self.addCleanup(p.stop)

    def test_kind_and_country_facets_one_page(self):
        def answer(payload):
            if not payload["appliedFacets"]:
                return 200, json.dumps(wd_page([("Financial Analyst", "Montreal Area")], total=2000))
            return 200, json.dumps(wd_page([("Data science", "Paris Area"), ("Contrôle de gestion", "Toulouse Area")]))
        fake = Fake({self.API: answer})
        offers, error, remark = entreprises.read({"ats": "workday", "slug": "acme.wd3/Careers"}, fake, SETTINGS)
        self.assertIsNone(error)
        self.assertEqual(fake.calls[1][1]["appliedFacets"], {"workerSubType": ["trn"], "locationCountry": ["fr-id"]})
        self.assertEqual(fake.calls[1][1]["searchText"], "")
        self.assertEqual([o["titre"] for o in offers], ["Data science", "Contrôle de gestion"])
        self.assertTrue(all(entreprises.wanted(o, SETTINGS) is (o["lieu"] == "Paris Area") for o in offers))
        self.assertIsNone(remark)

    def test_429_stops_and_keeps_what_was_read(self):
        pages = iter([(200, json.dumps(wd_page([], total=0))),
                      (200, json.dumps(wd_page([(f"Stage {i}", "Paris") for i in range(20)], total=45))),
                      (429, "")])
        fake = Fake({self.API: lambda payload: next(pages)})
        offers, error, remark = entreprises.read({"ats": "workday", "slug": "acme.wd3/Careers"}, fake, SETTINGS)
        self.assertEqual((len(offers), error), (20, None))
        self.assertIn("429", remark)
        self.assertEqual(len(fake.calls), 3)            # no new try after the 429

    def test_first_request_refused(self):
        offers, error, _ = entreprises.read({"ats": "workday", "slug": "acme.wd3/Careers"}, Fake({self.API: (429, "")}), SETTINGS)
        self.assertEqual(offers, [])
        self.assertIn("429", error)

    def test_no_kind_facet_searches_the_word(self):
        plain = {"total": 1, "facets": [], "jobPostings": [{"title": "Stage ML", "externalPath": "/job/x_R1", "locationsText": "Paris"}]}
        fake = Fake({self.API: (200, json.dumps(plain))})
        offers, _, remark = entreprises.read({"ats": "workday", "slug": "acme.wd3/Careers"}, fake, SETTINGS)
        self.assertEqual(fake.calls[1][1]["searchText"], "stage")
        self.assertEqual(len(offers), 1)
        self.assertIn("recherche du mot", remark)


class Zone(unittest.TestCase):
    def test_places_of_the_zone(self):
        keep = ["Palaiseau, France", "Île-de-France", "France", "Remote - France", "Hybrid, FR", "Saint-Denis", "Paris Area",
                "Lannion", "Cesson-Sévigné, France", "Brest", "Clapiers", "3 Locations", ""]
        drop = ["Berlin", "Lyon", "Remote - Germany", "Toulouse Area", "Space Center, Houston"]
        for lieu in keep:
            self.assertTrue(entreprises.wanted({"titre": "Stage data", "contrat": "", "lieu": lieu}, SETTINGS), lieu)
        for lieu in drop:
            self.assertFalse(entreprises.wanted({"titre": "Stage data", "contrat": "", "lieu": lieu}, SETTINGS), lieu)

    def test_zone_comes_from_the_settings(self):
        lyon = {**SETTINGS, "lieux": ["Lyon"]}
        self.assertTrue(entreprises.wanted({"titre": "Stage", "contrat": "", "lieu": "Villeurbanne"}, lyon))
        self.assertFalse(entreprises.wanted({"titre": "Stage", "contrat": "", "lieu": "Palaiseau"}, lyon))
        berlin = {**SETTINGS, "lieux": ["Berlin"], "teletravail": False}
        self.assertFalse(entreprises.wanted({"titre": "Stage", "contrat": "", "lieu": "France"}, berlin))
        self.assertFalse(entreprises.wanted({"titre": "Stage", "contrat": "", "lieu": "Remote - France"}, {**SETTINGS, "teletravail": False}))

    def test_internship_words(self):
        for title in ["Trainee Data Science", "Working Student ML", "Student Researcher", "Stagiaire data"]:
            self.assertTrue(entreprises.wanted({"titre": title, "contrat": "", "lieu": "Paris"}, SETTINGS), title)
        self.assertEqual(entreprises.why_not({"titre": "Data Scientist", "contrat": "CDI", "lieu": "Paris"}, SETTINGS), "type de poste")
        self.assertEqual(entreprises.why_not({"titre": "Stage", "contrat": "", "lieu": "Lyon"}, SETTINGS), "lieu")


class Sources(unittest.TestCase):
    TEXT = """# Sources
## Pages carrière
- Exemple Musique : https://www.musique.example/jobs
- Quillon IA (ML et assurance) : https://jobs.ashbyhq.com/quillon
- Delta — page carrière : https://delta.example/jobs — Adresse lue : https://boards-api.greenhouse.io/v1/boards/delta/jobs
- Alpha, Beta : https://alpha.teamtailor.com, https://beta.teamtailor.com

## Vérification express
| Structure | Page carrière | Adresse lue |
|---|---|---|
| Gamma AI | https://jobs.ashbyhq.com/gamma.ai | https://api.ashbyhq.com/posting-api/job-board/gamma.ai |
| Delta Vidéo | https://delta-video.example/careers | https://deltavideo.wd5.myworkdayjobs.com/Delta_Intern |

## Exclus (armement, profil.md) — non lus par la veille
- Exemple Défense : https://jobs.lever.co/exemple-defense

## Adresses à vérifier
- Morte : https://jobs.ashbyhq.com/morte (404 le 2026-12-17, 2 passages)
"""

    def test_names_and_boards(self):
        got = [(c["nom"], c["ats"], c["slug"]) for c in entreprises.from_sources(self.TEXT)]
        self.assertEqual(got, [("Quillon IA", "ashby", "quillon"), ("Delta", "greenhouse", "delta"),
                               ("Alpha", "teamtailor", "alpha"), ("Beta", "teamtailor", "beta"),
                               ("Gamma AI", "ashby", "gamma.ai"), ("Delta Vidéo", "workday", "deltavideo.wd5/Delta_Intern")])

    def test_followed_reads_the_file(self):
        aide.reset()
        (DATA / "sources.md").write_text(self.TEXT, encoding="utf-8")
        cles = [c["cle"] for c in entreprises.followed(entreprises.load())]
        self.assertIn("workday:deltavideo.wd5/delta_intern", cles)
        self.assertNotIn("lever:exemple-defense", cles)
        self.assertNotIn("ashby:morte", cles)


class States(unittest.TestCase):
    def setUp(self):
        aide.reset()
        (DATA / "entreprises.json").write_text(json.dumps({"entreprises": [
            {"nom": "Acme", "ats": "teamtailor", "slug": "acme"}, {"nom": "Wk", "ats": "welcomekit", "slug": "vide"},
            {"nom": "Sr", "ats": "smartrecruiters", "slug": "Inconnue"}]}), encoding="utf-8")
        self.fake = Fake({"https://acme.teamtailor.com/jobs.rss": (200, TEAMTAILOR),
                          "https://vide.welcomekit.co/": (200, "<html><body>Aucune offre</body></html>"),
                          "https://api.smartrecruiters.com/v1/companies/Inconnue/postings?limit=100": (200, '{"totalFound":0,"content":[]}')})

    def run_once(self):
        return entreprises.run(fetch=self.fake, settings=SETTINGS)

    def test_sorted_offers_are_not_new_again(self):
        data = self.run_once()
        url = "https://acme.teamtailor.com/jobs/1-stage-data"
        self.assertEqual([o["url"] for o in entreprises.new_offers(data)], [url])
        self.assertEqual(entreprises.mark([url + "/"], "ecartee"), ([url], []))
        data = self.run_once()
        self.assertEqual(data["trouvees"][url]["etat"], "ecartee")
        self.assertEqual(entreprises.new_offers(data), [])          # not notified again

    def test_added_to_offres_csv_becomes_added(self):
        self.run_once()
        url = "https://acme.teamtailor.com/jobs/1-stage-data"
        with open(DATA / "offres.csv", "a", encoding="utf-8") as f:
            f.write(f"3;2026-12-18;Acme;Stage Data Scientist;Rennes;4 mois;;{url};4;nouvelle;;Éthique ✅ : rien.\n")
        data = entreprises.load()
        self.assertEqual(entreprises.mark_added(data), 1)
        self.assertEqual(data["trouvees"][url]["etat"], "ajoutee")

    def test_empty_boards_are_flagged(self):
        res = self.run_once()["resultats"]
        self.assertIn("identifiant", res["smartrecruiters:inconnue"]["remarque"])
        self.assertIn("identifiant", res["welcomekit:vide"]["remarque"])
        self.assertNotIn("remarque", res["teamtailor:acme"])

    def test_empty_twice_is_flagged(self):
        self.fake.answers["https://acme.teamtailor.com/jobs.rss"] = (200, '<rss><channel></channel></rss>')
        self.assertNotIn("remarque", self.run_once()["resultats"]["teamtailor:acme"])
        self.assertIn("deux passages", self.run_once()["resultats"]["teamtailor:acme"]["remarque"])

    def test_out_of_zone_offers_are_listed(self):
        self.fake.answers["https://acme.teamtailor.com/jobs.rss"] = (200, TEAMTAILOR.replace("Cesson-Sévigné", "Lyon"))
        data = self.run_once()
        self.assertEqual([e["lieu"] for e in data["ecartees"]], ["Lyon, France"])


class Workable(unittest.TestCase):
    def test_one_wrong_address_does_not_block_the_others_more(self):
        companies = [{"nom": n, "ats": "workable", "slug": n, "cle": f"workable:{n}"} for n in ("faux", "bon")]
        fake = Fake({})
        with mock.patch.object(entreprises, "SPACING", 0):
            results = entreprises.read_all(companies, fake, SETTINGS)
        self.assertEqual(len(fake.calls), 1)               # after the 404, Workable is left alone
        self.assertIn("Workable", results[1][2])


if __name__ == "__main__":
    unittest.main()


class SmartRecruitersPages(unittest.TestCase):
    """100 offers a page: the next pages are read too, up to SR_PAGES."""

    def page(self, start, n):
        return json.dumps({"totalFound": 238, "content": [
            {"id": str(i), "name": f"Poste {i}", "company": {"identifier": "Acme"}, "location": {"city": "Montpellier"}}
            for i in range(start, start + n)]})

    def test_every_page_is_read(self):
        base = "https://api.smartrecruiters.com/v1/companies/Acme/postings?limit=100"
        fake = Fake({base: (200, self.page(0, 100)), base + "&offset=100": (200, self.page(100, 100)),
                     base + "&offset=200": (200, self.page(200, 38))})
        with mock.patch.object(entreprises.time, "sleep"):
            offers, error, remark = entreprises.read({"ats": "smartrecruiters", "slug": "Acme"}, fake, SETTINGS)
        self.assertEqual((len(offers), error, remark), (238, None, None))
        self.assertEqual(len(fake.calls), 3)

    def test_a_failed_page_keeps_what_was_read(self):
        base = "https://api.smartrecruiters.com/v1/companies/Acme/postings?limit=100"
        fake = Fake({base: (200, self.page(0, 100)), base + "&offset=100": (429, "")})
        with mock.patch.object(entreprises.time, "sleep"):
            offers, error, remark = entreprises.read({"ats": "smartrecruiters", "slug": "Acme"}, fake, SETTINGS)
        self.assertEqual((len(offers), error), (100, None))
        self.assertEqual(remark, "238 offres en ligne, 100 lues")
