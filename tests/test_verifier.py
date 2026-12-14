"""Checking that offers are still online: career-site APIs, pacing per site, 429."""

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


if __name__ == "__main__":
    unittest.main()
