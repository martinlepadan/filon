"""Checking that offers are still online: career-site APIs, pacing per site, 429, error pages, aggregators."""

import socket
import threading
import time
import unittest
from unittest import mock

from tests import aide  # noqa: F401  (puts app/ on the path, data in a temp folder)

import verifier  # noqa: E402

WD = "https://acme.wd5.myworkdayjobs.com/Acme_Intern/job/Rennes-France/Intern--Vision_REQ-1"


class Workday(unittest.TestCase):
    def test_asks_the_public_api_not_the_page(self):
        with mock.patch.object(verifier, "fetch", return_value=(200, "{}")) as f:
            self.assertEqual(verifier.check(WD)["etat"], "en_ligne")
        f.assert_called_once_with("https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Acme_Intern/job/Rennes-France/Intern--Vision_REQ-1")

    def test_language_prefix_and_query(self):
        url = "https://acme.wd3.myworkdayjobs.com/fr-FR/Careers/job/Paris/Stage_R-9?source=x"
        with mock.patch.object(verifier, "fetch", return_value=(404, "")) as f:
            self.assertEqual(verifier.check(url), {"etat": "retiree", "detail": "absente de l'API Workday"})
        f.assert_called_once_with("https://acme.wd3.myworkdayjobs.com/wday/cxs/acme/Careers/job/Paris/Stage_R-9")

    def test_rate_limited_is_unknown(self):
        with mock.patch.object(verifier, "fetch", return_value=(429, "")):
            self.assertEqual(verifier.check(WD)["etat"], "inconnu")


class Pacing(unittest.TestCase):
    def test_one_request_at_a_time_per_site(self):
        busy: dict[str, int] = {}
        worst: dict[str, int] = {}
        lock = threading.Lock()

        def fake(url):
            host = url.split("/")[2]
            with lock:
                busy[host] = busy.get(host, 0) + 1
                worst[host] = max(worst.get(host, 0), busy[host])
            time.sleep(0.02)
            with lock:
                busy[host] -= 1
            return {"etat": "en_ligne", "detail": url}

        urls = [f"https://a.example/{i}" for i in range(4)] + [f"https://b.example/{i}" for i in range(3)]
        with mock.patch.object(verifier, "check", side_effect=fake), mock.patch.object(verifier, "SPACING", 0):
            out = verifier.check_all(urls)
        self.assertEqual([r["detail"] for r in out], urls)          # order kept
        self.assertEqual(worst, {"a.example": 1, "b.example": 1})

    def test_retry_after_is_bounded(self):
        self.assertEqual(verifier.retry_after("3", 0), 3)
        self.assertEqual(verifier.retry_after("600", 0), verifier.MAX_WAIT)
        self.assertEqual(verifier.retry_after(None, 1), 20)
        self.assertEqual(verifier.retry_after("Wed, 21 Oct 2026 07:28:00 GMT", 0), 10)
        self.assertEqual(verifier.retry_after("nan", 0), 10)
        self.assertEqual(verifier.retry_after("inf", 1), 20)

    def test_after_a_429_the_site_is_left_alone(self):
        urls = [WD, WD.replace("REQ-1", "REQ-2"), WD.replace("REQ-1", "REQ-3")]
        with mock.patch.object(verifier, "fetch", return_value=(429, "")) as f, mock.patch.object(verifier, "SPACING", 0):
            out = verifier.check_all(urls)
        self.assertEqual(f.call_count, 1)
        self.assertEqual({r["etat"] for r in out}, {"inconnu"})
        self.assertIn("pas redemandé", out[2]["detail"])

    def test_no_new_try_on_workday_and_workable(self):
        with mock.patch.object(verifier, "_open", return_value=(429, "", "")) as o:
            verifier.fetch(WD)
            verifier.fetch("https://apply.workable.com/api/v1/widget/accounts/x")
            verifier.fetch("https://example.org/job/1")
        self.assertEqual([c.args[3] for c in o.call_args_list], [0, 0, verifier.RETRIES])


class Pages(unittest.TestCase):
    def page(self, status, body, final=None, url="https://jobs.example.org/offres/2026-99999"):
        with mock.patch.object(verifier, "fetch_page", return_value=(status, body, final or url)):
            return verifier.check(url)

    def test_error_page_in_200(self):
        soft_404 = ("<html><head><title>Erreur</title></head><body>La page que vous cherchez à atteindre "
                 "ne peut pas être trouvée. Il est possible qu'elle ait été supprimée.</body></html>")
        self.assertEqual(self.page(200, soft_404)["etat"], "retiree")
        self.assertEqual(self.page(200, "<title>404 - Page</title><p>Oups</p>")["etat"], "retiree")

    def test_a_real_offer_stays_online(self):
        self.assertEqual(self.page(200, "<title>Stage : analyse d'erreurs de modèles</title><p>Postuler</p>")["etat"], "en_ligne")
        self.assertEqual(self.page(200, "<title>Error analysis intern</title>")["etat"], "en_ligne")

    def test_redirect_to_the_list(self):
        res = self.page(200, "<title>Nos offres</title>", final="https://jobs.example.org/offres")
        self.assertEqual(res["etat"], "retiree")
        self.assertEqual(self.page(200, "<title>Accueil</title>", final="https://jobs.example.org/")["etat"], "retiree")
        self.assertEqual(self.page(200, "<title>x</title>", final="https://login.example.com/sso")["etat"], "inconnu")
        same = self.page(200, "<title>Stage</title>", final="https://jobs.example.org/fr/offres/2026-99999-stage-ia")
        self.assertEqual(same["etat"], "en_ligne")

    def test_aggregators_are_not_asked(self):
        for url in ["https://www.hellowork.com/fr-fr/emplois/1.html", "https://fr.indeed.com/viewjob?jk=1",
                    "https://www.apec.fr/candidat/offre/1", "https://www.jobteaser.com/fr/job-offers/1",
                    "https://www.welcometothejungle.com/fr/companies/x/jobs/y"]:
            with mock.patch.object(verifier, "fetch_page") as p, mock.patch.object(verifier, "fetch") as f:
                res = verifier.check(url)
            self.assertEqual(res["etat"], "inconnu", url)
            self.assertIn("à vérifier toi-même", res["detail"])
            p.assert_not_called()
            f.assert_not_called()

    def test_european_lever(self):
        url = "https://jobs.eu.lever.co/acme/0f8e1c2a-1111-2222-3333-444455556666"
        with mock.patch.object(verifier, "fetch", return_value=(404, "")) as f:
            self.assertEqual(verifier.check(url)["etat"], "retiree")
        f.assert_called_once_with("https://api.eu.lever.co/v0/postings/acme/0f8e1c2a-1111-2222-3333-444455556666")

    def test_workable_by_its_api(self):
        url = "https://apply.workable.com/acme/j/AB12CD/"
        with mock.patch.object(verifier, "fetch", return_value=(200, '{"jobs": [{"shortcode": "AB12CD"}]}')):
            self.assertEqual(verifier.check(url)["etat"], "en_ligne")
        with mock.patch.object(verifier, "fetch", return_value=(200, '{"jobs": []}')):
            self.assertEqual(verifier.check(url)["etat"], "retiree")


class Summary(unittest.TestCase):
    def test_unknown_offers_are_listed_by_site(self):
        data = {"verifie_le": "2026-12-18T09:00:00", "offres": {
            "o-1": {"etat": "inconnu", "detail": "HelloWork refuse les vérifications automatiques : à vérifier toi-même",
                    "url": "https://www.hellowork.com/a"},
            "o-2": {"etat": "inconnu", "detail": "HelloWork refuse…", "url": "https://www.hellowork.com/b"},
            "o-3": {"etat": "retiree", "detail": "HTTP 404", "url": "https://x.example/3"},
            "o-4": {"etat": "en_ligne", "detail": "API Lever", "url": "https://jobs.lever.co/a/b"}}}
        text = verifier.summary(data)
        self.assertIn("1 retirée, 2 non vérifiables", text)
        self.assertIn("non vérifiable sur hellowork.com : o-1, o-2", text)


if __name__ == "__main__":
    unittest.main()


class AdressesPubliques(unittest.TestCase):
    """The script runs outside Claude's sandbox: only public web addresses are opened."""

    def test_local_files_and_addresses_are_refused(self):
        for url in ("file:///etc/passwd", "http://127.0.0.1:8787/api/etat", "http://[::1]/", "http://10.0.0.2/",
                    "http://192.168.1.1/", "http://169.254.169.254/latest/", "ftp://8.8.8.8/", "http:///x"):
            self.assertFalse(verifier.public_url(url), url)
        self.assertTrue(verifier.public_url("https://8.8.8.8/emplois"))

    def test_nothing_is_opened_for_a_refused_address(self):
        with mock.patch.object(verifier._OPENER, "open") as o:
            self.assertEqual(verifier.fetch("http://127.0.0.1:8787/api/etat")[0], 0)
        o.assert_not_called()

    def test_the_connected_address_is_checked_too(self):
        """A name that resolves to a public address when checked, then to this machine (DNS rebinding)."""
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        self.addCleanup(srv.close)
        url = f"http://127.0.0.1:{srv.getsockname()[1]}/"
        with mock.patch.object(verifier, "public_url", return_value=True):
            status, body = verifier.fetch(url, retries=0)
        self.assertEqual(status, 0)
        srv.settimeout(1)
        conn, _ = srv.accept()                      # the connection was made...
        self.addCleanup(conn.close)
        conn.settimeout(1)
        self.assertEqual(conn.recv(100), b"")       # ...and closed before any request was sent


class TitreErreur(unittest.TestCase):
    def test_error_titles_and_long_titles(self):
        import time
        import verifier
        for title, is_error in [("Erreur 404 - Inria", True), ("Page not found", True), ("404 | Site", True), ("Erreur", True),
                                ("Stage error analysis", False), ("Errors in ML - Acme", False)]:
            self.assertEqual(bool(verifier.error_title(f"<title>{title}</title>")), is_error, title)
        start = time.monotonic()
        verifier.error_title("<title>" + "a" * 1_000_000 + "</title>")   # a hostile page: still instant
        self.assertLess(time.monotonic() - start, 1)
