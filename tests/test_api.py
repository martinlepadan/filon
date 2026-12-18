"""The HTTP API, end to end, on a real server bound to a free port."""

import json
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from io import BytesIO

from tests import DATA, aide

import server  # noqa: E402

BASE = f"http://127.0.0.1:{server.PORT}"
HOST = f"localhost:{server.PORT}"


def call(path, body=None, headers=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(BASE + path, data=data, headers={"Host": HOST, "Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        text = e.read()
        try:
            return e.code, json.loads(text or b"{}")
        except json.JSONDecodeError:      # « Hôte refusé » is plain text
            return e.code, {"error": text.decode()}


class Api(unittest.TestCase):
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

    def suivi(self):
        return json.loads((DATA / "suivi.json").read_text()) if (DATA / "suivi.json").exists() else {}

    # --- reading
    def test_state(self):
        code, st = call("/api/state")
        self.assertEqual(code, 200)
        offers = {i["id"]: i for i in st["items"]}
        self.assertEqual(offers["o-1"]["payMin"], 1200)
        self.assertIn("duree", offers["o-1"]["flags"])
        self.assertIn("dates", offers["o-2"]["flags"])
        self.assertEqual(offers["o-1"]["ville"], "Paris")
        self.assertEqual(st["periode"], "4 mois, de mai à août 2027")

    def test_rows_with_a_strange_id_are_left_out(self):
        with (DATA / "offres.csv").open("a", encoding="utf-8") as f:
            f.write('3" onmouseover="x;2026-12-03;Evil;Titre;Paris;;;;;nouvelle;;\n')
        ids = [i["id"] for i in call("/api/state")[1]["items"]]
        self.assertEqual(ids, ["o-1", "o-2"])

    def test_other_host_is_refused(self):
        code, _ = call("/api/state", headers={"Host": "evil.example:80"})
        self.assertEqual(code, 403)

    def test_other_origin_cannot_write(self):
        code, _ = call("/api/item/o-1", {"notes": "x"}, headers={"Origin": "http://evil.example"})
        self.assertEqual(code, 403)
        self.assertFalse((DATA / "suivi.json").exists())

    # --- cards
    def test_invalid_patch_writes_nothing(self):
        before = (DATA / "offres.csv").read_text()
        code, _ = call("/api/item/o-1", {"status": "clos", "closeReason": "refus", "questions": {"paie": {"etat": "peut-être"}}})
        self.assertEqual(code, 400)
        self.assertEqual((DATA / "offres.csv").read_text(), before)

    def test_status_goes_to_the_csv(self):
        code, _ = call("/api/item/o-2", {"status": "clos", "closeReason": "refus"})
        self.assertEqual(code, 200)
        self.assertIn(";refus;", (DATA / "offres.csv").read_text())

    def test_pay_answer_replaces_unknown_pay(self):
        q = {"paie": {"etat": "repondue", "date": "2026-12-13", "montant": 1300}}
        self.assertEqual(call("/api/item/o-2", {"questions": q})[0], 200)
        item = next(i for i in call("/api/state")[1]["items"] if i["id"] == "o-2")
        self.assertEqual((item["payMin"], item["pay"], item["payOffer"]), (1300, "1\xa0300 €", None))
        self.assertEqual(call("/api/item/o-2", {"questions": {"paie": {"etat": "repondue", "date": "2026-12-13", "montant": -5}}})[0], 400)

    def test_duration_accepted_removes_the_flag(self):
        call("/api/item/o-1", {"questions": {"duree": {"etat": "oui", "date": "2026-12-13"}}})
        item = next(i for i in call("/api/state")[1]["items"] if i["id"] == "o-1")
        self.assertNotIn("duree", item["flags"])
        call("/api/item/o-1", {"questions": {"duree": None}})
        self.assertNotIn("questions", self.suivi()["items"]["o-1"])

    def test_journal(self):
        entry = {"date": "2026-12-13", "questions": "Expliquer l'AUC", "coince": "", "ressenti": "bien"}
        self.assertEqual(call("/api/item/o-1", {"journalAdd": entry})[0], 200)
        self.assertEqual(call("/api/item/o-1", {"journalAdd": {"date": "2026-12-13"}})[0], 400)   # empty
        self.assertEqual(len(self.suivi()["items"]["o-1"]["journal"]), 1)
        call("/api/item/o-1", {"journalRemove": 0})
        self.assertEqual(self.suivi()["items"]["o-1"]["journal"], [])

    def test_add_offer(self):
        code, res = call("/api/offre", {"intitule": "Stage MLOps", "structure": "Gamma", "remuneration": "1 100 €", "url": "https://x.example/1"})
        self.assertEqual(code, 200)
        self.assertEqual(res["id"], "o-3")
        self.assertEqual(next(i for i in res["items"] if i["id"] == "o-3")["payMin"], 1100)
        self.assertEqual(call("/api/offre", {"intitule": "Sans structure"})[0], 400)
        self.assertEqual(call("/api/offre", {"intitule": "A", "structure": "B", "url": "javascript:alert(1)"})[0], 400)

    # --- setup
    def test_first_setup_writes_settings_and_profile(self):
        aide.reset(reglages=False)
        self.assertIsNone(call("/api/state")[1]["reglages"]["configure_le"])
        body = {"reglages": {"periode": {"debut": "2027-04", "fin": "2027-09"}, "lieux": ["Lyon"], "remuneration_min": 900},
                "competences": ["Python"], "regenerer_profil": False}
        code, res = call("/api/reglages", body)
        self.assertEqual(code, 200)
        self.assertTrue(res["profilEcrit"])          # no profile yet: written anyway
        self.assertIn("Lyon", (DATA / "profil.md").read_text())
        self.assertEqual(self.suivi()["skills"], {"Python": "ok"})
        self.assertEqual(call("/api/reglages", {"reglages": {"periode": {"debut": "avril"}}})[0], 400)

    def test_bookmark_ad_goes_to_the_open_window(self):
        self.assertEqual(call("/api/vers-fenetre", {"capture": '{"u": "https://x"}'}), (200, {"fenetre": False}))   # no window
        got = []
        server.WINDOW_CAPTURE = lambda raw: got.append(raw) or True
        try:
            self.assertEqual(call("/api/vers-fenetre", {"capture": '{"u": "https://x"}'}), (200, {"fenetre": True}))
            self.assertEqual(call("/api/vers-fenetre", {"capture": 3})[0], 400)
        finally:
            server.WINDOW_CAPTURE = None
        self.assertEqual(got, ['{"u": "https://x"}'])

    def test_profile_is_kept_unless_asked(self):
        (DATA / "profil.md").write_text("Mon profil", encoding="utf-8")
        call("/api/reglages", {"reglages": aide.REGLAGES})
        self.assertEqual((DATA / "profil.md").read_text(), "Mon profil")
        call("/api/reglages", {"reglages": aide.REGLAGES, "regenerer_profil": True})
        self.assertNotEqual((DATA / "profil.md").read_text(), "Mon profil")
        self.assertTrue(any(p.name.startswith("profil-") for p in (DATA / "sauvegardes").iterdir()))
        with (DATA / "profil.md").open("a", encoding="utf-8") as f:          # the veille adds a section…
            f.write("\n## Contacts directs\n- Des chercheurs, pas des RH.\n")
        call("/api/reglages", {"reglages": {**aide.REGLAGES, "lieux": ["Lyon"]}, "regenerer_profil": True})
        text = (DATA / "profil.md").read_text()
        self.assertIn("Lyon", text)                                         # …the rewrite follows the settings
        self.assertIn("## Contacts directs\n- Des chercheurs, pas des RH.", text)   # and keeps it

    def test_cv_upload(self):
        doc = BytesIO()
        with zipfile.ZipFile(doc, "w") as z:
            z.writestr("word/document.xml", "<w:document><w:p><w:t>Python et SQL</w:t></w:p><w:p><w:t>Docker</w:t></w:p></w:document>")
        code, res = call("/api/cv", raw=doc.getvalue(), headers={"X-Filename": "mon-cv.docx", "Content-Type": "application/octet-stream"})
        self.assertEqual(code, 200)
        self.assertIn("Python et SQL", res["texte"])
        self.assertEqual(set(res["competences"]), {"Python", "SQL", "Docker"})
        self.assertEqual(res["fichier"], "cv/cv.docx")
        code, _ = call("/api/cv", raw=b"not a pdf", headers={"X-Filename": "cv.pdf"})
        self.assertEqual(code, 400)
        code, _ = call("/api/cv", raw=b"x", headers={"X-Filename": "cv.exe"})
        self.assertEqual(code, 400)

    def test_unreadable_new_cv_clears_the_old_text(self):
        (DATA / "cv").mkdir(exist_ok=True)
        (DATA / "cv" / "cv.txt").write_text("Ancien CV", encoding="utf-8")
        doc = BytesIO()
        with zipfile.ZipFile(doc, "w") as z:
            z.writestr("autre.xml", "rien")
        code, res = call("/api/cv", raw=doc.getvalue(), headers={"X-Filename": "nouveau.docx"})
        self.assertEqual(code, 200)
        self.assertFalse(res["texte_present"])
        self.assertTrue(any(p.name.startswith("cv-") for p in (DATA / "sauvegardes").iterdir()))

    def test_patch_fields_are_checked(self):
        for bad in ({"nextAction": {"date": "bientôt"}}, {"notes": 3}, {"pieces": "cv.pdf"}, {"links": ["../x"]}):
            code, _ = call("/api/item/o-1", bad)
            self.assertEqual(code, 400, bad)
        code, _ = call("/api/item/o-1", {"nextAction": {"date": "2027-01-10", "label": "Relancer"}, "links": ["o-2"], "notes": "ok"})
        self.assertEqual(code, 200)

    # --- files
    def test_only_listed_pieces_open(self):
        (DATA / "pieces").mkdir()
        (DATA / "pieces" / "lettre.pdf").write_bytes(b"%PDF")
        st = call("/api/state")[1]
        self.assertEqual(st["pieces"], ["pieces/lettre.pdf"])
        for bad in ("../offres.csv", "offres.csv", "/etc/passwd", "pieces/../suivi.json"):
            self.assertEqual(call("/api/open", {"path": bad})[0], 400, bad)

    def test_a_backup_is_made_before_the_first_write_of_the_day(self):
        call("/api/item/o-1", {"notes": "x"})
        copies = [p for p in (DATA / "sauvegardes").iterdir() if p.is_dir()]
        self.assertEqual(len(copies), 1)
        self.assertTrue((copies[0] / "offres.csv").exists())


if __name__ == "__main__":
    unittest.main()
