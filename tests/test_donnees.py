"""Data files as they really are: broken by a crash, a hand edit, a spreadsheet or an LLM. Nothing is lost,
nothing is overwritten, the app keeps answering and says what is wrong (/api/state « dataErrors »)."""

import base64
import hashlib
import json
import os
import re
import threading
import unittest
import urllib.request
from datetime import date, timedelta
from unittest import mock

from tests import DATA, aide
from tests.test_api import BASE, HOST, call

import affinite  # noqa: E402
import alerte  # noqa: E402
import reglages  # noqa: E402
import sauvegarde  # noqa: E402
import server  # noqa: E402

HEADER = aide.OFFRES.splitlines()[0]


def codes(st, fichier=None):
    return [p["code"] for p in st["dataErrors"] if fichier is None or p["fichier"] == fichier]


class WithServer(unittest.TestCase):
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
        sauvegarde._failed_at, sauvegarde.ERREUR = None, None

    def tearDown(self):
        affinite.ILLISIBLES.clear()

    def offres(self, *lines, header=HEADER, encoding="utf-8"):
        (DATA / "offres.csv").write_bytes(("\n".join([header, *lines]) + "\n").encode(encoding))

    def items(self):
        code, st = call("/api/state")
        self.assertEqual(code, 200)
        return {i["id"]: i for i in st["items"]}, st


class UnreadableJson(WithServer):
    """B1: an unreadable suivi.json (or gouts.json…) is never replaced by an empty one."""

    def test_unreadable_suivi_is_kept_and_refused(self):
        broken = '{"items": {"o-1": {"notes": "appeler Paul"}}, '
        (DATA / "suivi.json").write_text(broken, encoding="utf-8")
        items, st = self.items()                                   # the app still opens
        self.assertIn("o-1", items)
        err = next(p for p in st["dataErrors"] if p["fichier"] == "suivi.json")
        self.assertEqual((err["code"], err["grave"]), ("illisible", True))
        self.assertTrue((DATA / err["copie"]).exists())
        self.assertEqual((DATA / err["copie"]).read_text(encoding="utf-8"), broken)
        code, res = call("/api/visit", {})                         # sent at every opening
        self.assertEqual(code, 409)
        self.assertEqual(res["illisible"], "suivi.json")
        self.assertIn("suivi.json est illisible", res["error"])
        self.assertEqual(call("/api/item/o-1", {"notes": "x"})[0], 409)
        self.assertEqual(call("/api/item/o-1", {"status": "clos", "closeReason": "refus"})[0], 409)
        self.assertNotIn(";refus;", (DATA / "offres.csv").read_text())          # nothing half done
        self.assertEqual((DATA / "suivi.json").read_text(encoding="utf-8"), broken)
        self.items()
        self.assertEqual(len(list(DATA.glob("suivi.json.illisible-*"))), 1)       # one copy per content
        (DATA / "suivi.json").write_text('{"items": {"o-1": {"notes": "appeler Paul"}}}', encoding="utf-8")
        self.assertEqual(call("/api/visit", {})[0], 200)                         # fixed: writable again
        _, st = self.items()
        self.assertNotIn("illisible", codes(st))
        self.assertEqual(json.loads((DATA / "suivi.json").read_text())["items"]["o-1"]["notes"], "appeler Paul")

    def test_wrong_types_count_as_unreadable(self):
        for name, content in (("suivi.json", '{"items": []}'), ("suivi.json", '[1, 2]'), ("gouts.json", '{"swipes": []}'),
                              ("etiquettes.json", '{"offres": [1]}'), ("en_ligne.json", '{"offres": [1]}'),
                              ("journal_veille.json", '{"passages": null}'), ("fiches.json", '{"offres": "x"}'),
                              ("suivi.json", b'{"items": {"o-1": {"notes": "\xe9t\xe9"}}}')):
            aide.reset()
            path = DATA / name
            path.write_bytes(content if isinstance(content, bytes) else content.encode())
            _, st = self.items()
            self.assertIn(name, [p["fichier"] for p in st["dataErrors"] if p["code"] == "illisible"], name)

    def test_unreadable_gouts_refuses_the_swipe(self):
        (DATA / "gouts.json").write_text('{"swipes": {"o-9": {"choice": "oui"}}},', encoding="utf-8")
        self.assertEqual(call("/api/swipe/o-1", {"choice": "non"})[0], 409)
        self.assertEqual(json.loads((DATA / "offres.csv").read_text().count(";écartée;").__str__()), 0)
        self.assertTrue((DATA / "gouts.json").read_text().endswith("},"))

    def test_unreadable_settings_are_not_overwritten_by_the_setup(self):
        (DATA / "reglages.json").write_text("{oups", encoding="utf-8")
        self.assertEqual(call("/api/reglages", {"reglages": aide.REGLAGES})[0], 409)
        self.assertEqual((DATA / "reglages.json").read_text(), "{oups")

    def test_write_json_refuses_a_file_found_unreadable(self):
        (DATA / "gouts.json").write_text("[", encoding="utf-8")
        affinite.load_gouts()
        with self.assertRaises(affinite.FichierIllisible):
            affinite.save_gouts({"swipes": {}})


class BrokenCsv(WithServer):
    def test_short_row_does_not_break_the_app(self):                       # B2
        self.offres("1;2026-12-01;Alpha;Stage NLP;Paris;6 mois;;https://x/1;5;nouvelle;;ok", "2;2026-12-02;Beta")
        items, st = self.items()
        self.assertEqual(items["o-2"]["org"], "Beta")
        self.assertEqual(items["o-2"]["url"], "")
        p = next(p for p in st["dataErrors"] if p["code"] == "ligne_courte")
        self.assertEqual((p["fichier"], p["ligne"]), ("offres.csv", 3))
        (DATA / "contacts.csv").write_text(aide.CONTACTS + "Camille Durand;1\n", encoding="utf-8")
        items, _ = self.items()
        self.assertEqual(items["c-camille-durand"]["org"], "")
        self.assertIsInstance(alerte.pending_alerts(server.items_now(reglages.load(), server.load_suivi()), {}, {}), list)

    def test_long_row_loses_nothing(self):                                  # D3
        self.offres("1;2026-12-01;Alpha;Stage NLP;Paris;6 mois;;https://x/1;5;nouvelle;;Éthique ✅ : ok; 1 500 €/mois; durée à voir.",
                    "2;2026-12-02;Beta;Stage;Lyon;;;https://x/2;3;nouvelle;;")
        _, st = self.items()
        self.assertIn("ligne_longue", codes(st, "offres.csv"))
        self.assertEqual(call("/api/item/o-2", {"status": "a_faire"})[0], 200)   # rewrites the file
        row = server.read_csv(DATA / "offres.csv")[1][0]
        self.assertEqual(row["notes"], "Éthique ✅ : ok; 1 500 €/mois; durée à voir.")
        _, st = self.items()
        self.assertNotIn("ligne_longue", codes(st))

    def test_spreadsheet_files(self):                                       # D4
        line = "1;2026-12-01;Alpha;Stage NLP;Paris;6 mois;20/12/2026;https://x/1;5;nouvelle;;Durée à négocier dès l’été."
        for kind, write in (("bom", lambda: self.offres(line, header="﻿" + HEADER)),
                            ("separateur", lambda: self.offres(line.replace(";", ","), header=HEADER.replace(";", ","))),
                            ("encodage", lambda: self.offres(line, encoding="cp1252"))):
            aide.reset()
            write()
            items, st = self.items()
            self.assertEqual(items["o-1"]["org"], "Alpha", kind)
            self.assertEqual(items["o-1"]["deadline"], "2026-12-20", kind)
            self.assertEqual(items["o-1"]["remarks"], "Durée à négocier dès l’été.", kind)
            self.assertIn(kind, codes(st, "offres.csv"))
            code, res = call("/api/offre", {"intitule": "Stage data", "structure": "Gamma"})
            self.assertEqual((code, res["id"]), (200, "o-2"), kind)
            raw = (DATA / "offres.csv").read_bytes()
            self.assertTrue(raw.startswith(b"id;date_vue;"), kind)                 # back to « ; », UTF-8, no BOM
            self.assertEqual(server.read_csv(DATA / "offres.csv")[1][0]["structure"], "Alpha")

    def test_rows_without_a_numeric_id_are_named(self):
        self.offres("1;2026-12-01;Alpha;Stage;Paris;;;;;nouvelle;;", "x;2026-12-01;Beta;Stage;Paris;;;;;nouvelle;;")
        _, st = self.items()
        self.assertIn("id_invalide", codes(st))

    def test_no_id_column(self):
        self.offres("2026-12-01;Alpha", header="date_vue;structure")
        _, st = self.items()
        self.assertIn("colonne_absente", codes(st))
        self.assertEqual(call("/api/offre", {"intitule": "A", "structure": "B"})[0], 400)

    def test_missing_statut_column_is_added(self):
        (DATA / "contacts.csv").write_text("nom;affiliation;notes\nCamille Durand;Labo X;\n", encoding="utf-8")
        self.assertEqual(call("/api/item/c-camille-durand", {"status": "envoye"})[0], 200)
        header, rows = server.read_csv(DATA / "contacts.csv")
        self.assertEqual(header[-2:], ["statut", "date_contact"])
        self.assertEqual(rows[0]["statut"], "envoyé")
        items, _ = self.items()
        self.assertEqual(items["c-camille-durand"]["status"], "envoye")


class DuplicateIds(WithServer):                                             # D2
    def setUp(self):
        super().setUp()
        self.offres("1;2026-12-01;Alpha;Stage NLP;Paris;;;https://x/1;5;nouvelle;;",
                    "3;2026-12-01;Delta;Stage A;Paris;;;https://x/3;;nouvelle;;",
                    "3;2026-12-02;Epsilon;Stage B;Lyon;;;https://x/9;;nouvelle;;")

    def test_shown_once_and_named(self):
        _, st = self.items()
        self.assertEqual([i["org"] for i in st["items"] if i["id"] == "o-3"], ["Delta"])
        p = next(p for p in st["dataErrors"] if p["code"] == "id_double")
        self.assertEqual((p["id"], p["ligne"], p["grave"]), ("o-3", 4, True))

    def test_never_changes_two_rows(self):
        before = (DATA / "offres.csv").read_text()
        code, res = call("/api/item/o-3", {"status": "clos", "closeReason": "refus"})
        self.assertEqual((code, res["doublon"]), (409, "o-3"))
        self.assertEqual(call("/api/swipe/o-3", {"choice": "non"})[0], 409)
        self.assertEqual((DATA / "offres.csv").read_text(), before)
        self.assertFalse((DATA / "gouts.json").exists())
        self.assertEqual(call("/api/swipe/o-1", {"choice": "non"})[0], 200)       # the others still work

    def test_homonym_contacts(self):
        (DATA / "contacts.csv").write_text(aide.CONTACTS + "Camille Durand;1;A\nCamille Durand;2;B\n", encoding="utf-8")
        self.assertEqual(call("/api/item/c-camille-durand", {"status": "envoye"})[0], 409)


class Statuses(WithServer):                                                 # D6
    def test_variants_are_understood(self):
        for label, col in (("refusé", "clos"), ("Refusée.", "clos"), ("envoye", "envoye"), ("relance", "relance"),
                           ("acceptee", "clos"), ("entretien prévu le 3", "discussion"), ("en attente", "envoye"),
                           ("écartée", "clos"), ("", "nouveau"), ("  Nouvelle ", "nouveau"), ("à contacter", "nouveau"),
                           ("contacté", "envoye"), ("À faire", "a_faire")):
            self.assertEqual(server.known_status(label), col, label)

    def test_unknown_label_is_kept_and_said(self):
        self.offres("1;2026-12-01;Alpha;Stage NLP;Paris;;;https://x/1;5;on verra;;")
        items, st = self.items()
        self.assertEqual((items["o-1"]["status"], items["o-1"]["statutInconnu"]), ("a_faire", "on verra"))
        self.assertIn("statut_inconnu", codes(st))
        self.assertEqual(call("/api/swipe/o-1", {"choice": "non"})[0], 200)     # not « nouveau »: not closed by a swipe
        self.assertIn(";on verra;", (DATA / "offres.csv").read_text())          # the value is kept
        call("/api/item/o-1", {"status": "envoye"})
        items, st = self.items()
        self.assertIsNone(items["o-1"]["statutInconnu"])


class Dates(unittest.TestCase):
    def test_common_formats(self):
        for text, iso in (("2026-12-20", "2026-12-20"), ("2026-12-20T09:00", "2026-12-20"), ("20/12/2026", "2026-12-20"),
                          ("1/2/2027", "2027-02-01"), ("20.12.2026", "2026-12-20"), ("20-12-2026", "2026-12-20"),
                          ("2026/12/20", "2026-12-20"), ("20 décembre 2026", "2026-12-20"), ("1er déc. 2026", "2026-12-01"),
                          ("31/02/2027", None), ("bientôt", None), ("", None), ("Non indiqué", None)):
            self.assertEqual(server.read_date(text), iso, text)


class Errors(WithServer):
    def raw(self, path, data=b"{}", headers=None):
        req = urllib.request.Request(BASE + path, data=data, method="POST", headers={"Host": HOST, **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_an_internal_error_is_a_json_500(self):                         # D1
        with mock.patch.object(server, "state", side_effect=KeyError("boum")), \
                mock.patch("sys.stderr", new_callable=lambda: open(os.devnull, "w")):
            code, res = call("/api/state")
        self.assertEqual(code, 500)
        self.assertTrue(res["interne"])
        self.assertIn("KeyError", res["error"])
        self.assertEqual(call("/api/ping")[0], 200)

    def test_bad_lengths(self):
        import http.client
        for length, expected in (("-1", 400), ("abc", 400), (str(server.MAX_BODY + 1), 413)):
            conn = http.client.HTTPConnection("127.0.0.1", server.PORT, timeout=5)
            conn.putrequest("POST", "/api/visit", skip_host=True)
            conn.putheader("Host", HOST)
            conn.putheader("Content-Length", length)
            conn.endheaders()
            self.assertEqual(conn.getresponse().status, expected, length)
            conn.close()
        self.assertEqual(call("/api/profil", {"text": "x" * (server.MAX_TEXT + 1)})[0], 400)

    def test_security_headers(self):
        req = urllib.request.Request(BASE + "/", headers={"Host": HOST})
        with urllib.request.urlopen(req, timeout=10) as r:
            html, headers = r.read(), r.headers
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        csp = headers["Content-Security-Policy"]
        self.assertIn("frame-ancestors 'none'", csp)
        for script in re.findall(rb"<script>(.*?)</script>", html, re.S):     # the inline theme script still runs
            self.assertIn(f"'sha256-{base64.b64encode(hashlib.sha256(script).digest()).decode()}'", csp)
        self.assertNotIn("unsafe-inline' ;", csp.split("script-src")[1].split(";")[0])


class Opener(unittest.TestCase):
    def test_the_desktop_opener(self):
        with mock.patch.object(server.sys, "platform", "darwin"):
            self.assertEqual(server.opener_command(), "open")
        with mock.patch.object(server.sys, "platform", "linux"), mock.patch.object(server.shutil, "which", return_value=None):
            self.assertEqual(server.opener_command(), "xdg-open")


class TwoWindows(WithServer):
    def test_a_stale_window_gets_a_409(self):
        _, res = call("/api/item/o-1", {"notes": "fenêtre A", "maj": None})
        maj = res["entry"]["maj"]
        self.assertEqual(call("/api/item/o-1", {"notes": "fenêtre A, suite", "maj": maj})[0], 200)
        code, res = call("/api/item/o-1", {"notes": "fenêtre B", "maj": maj})       # B still has the old maj
        self.assertEqual((code, res["conflit"]), (409, "o-1"))
        self.assertEqual(res["entry"]["notes"], "fenêtre A, suite")
        self.assertEqual(call("/api/item/o-1", {"notes": "sans maj"})[0], 200)       # older clients: no check
        self.assertEqual(call("/api/item/o-1", {"maj": 3})[0], 400)

    def test_history_removed_by_content(self):
        call("/api/item/o-1", {"historyAdd": {"date": "2026-12-10", "text": "Candidature envoyée"}})
        call("/api/item/o-1", {"historyAdd": {"date": "2026-12-11", "text": "Note d'une autre fenêtre"}})
        call("/api/item/o-1", {"historyRemove": {"date": "2026-12-10", "text": "Candidature envoyée"}})
        hist = json.loads((DATA / "suivi.json").read_text())["items"]["o-1"]["history"]
        self.assertEqual([h["text"] for h in hist], ["Note d'une autre fenêtre"])

    def test_convention_checklist(self):
        self.assertEqual(call("/api/item/o-1", {"coches": {"convention": ["signee"], "kit": ["cv"]}})[0], 200)
        self.assertEqual(call("/api/item/o-1", {"coches": {"autre": []}})[0], 400)


class Backups(unittest.TestCase):
    def setUp(self):
        aide.reset()
        sauvegarde._failed_at, sauvegarde.ERREUR = None, None

    def test_restore_keeps_the_cv_and_new_files(self):                         # D5
        (DATA / "cv").mkdir()
        (DATA / "cv" / "cv.pdf").write_bytes(b"%PDF-1.4 original")
        (DATA / "cv" / "cv.txt").write_text("Python", encoding="utf-8")
        sauvegarde.daily()
        (DATA / "fiches.json").write_text("{}", encoding="utf-8")
        (DATA / "cv" / "cv.txt").write_text("Python et SQL", encoding="utf-8")
        before, extra = sauvegarde.restore_details(date.today().isoformat())
        self.assertEqual((DATA / "cv" / "cv.pdf").read_bytes(), b"%PDF-1.4 original")
        self.assertEqual((DATA / "cv" / "cv.txt").read_text(), "Python")
        self.assertEqual(extra, ["fiches.json"])
        self.assertTrue((DATA / "fiches.json").exists())
        self.assertTrue((before / "cv" / "cv.pdf").exists())                     # the copy before has it too
        sauvegarde.restore_details(date.today().isoformat(), strict=True)
        self.assertFalse((DATA / "fiches.json").exists())
        self.assertTrue((DATA / "cv" / "cv.pdf").exists())

    def test_a_failed_copy_is_tried_again_and_said(self):
        with mock.patch.object(sauvegarde, "_copy_into", side_effect=OSError(28, "No space left on device")), \
                mock.patch("sys.stderr", new_callable=lambda: open(os.devnull, "w")):
            self.assertIsNone(sauvegarde.daily())
        self.assertEqual(sauvegarde.ERREUR["code"], "sauvegarde")
        self.assertIn(sauvegarde.ERREUR, server.data_errors())
        self.assertIsNone(sauvegarde.daily())                     # not before 10 minutes
        sauvegarde._failed_at = None                              # 10 minutes later
        self.assertIsNotNone(sauvegarde.daily())                  # then again, and it works
        self.assertIsNone(sauvegarde.ERREUR)

    def test_unchanged_files_are_linked_not_copied(self):
        root = DATA / "sauvegardes"
        sauvegarde.daily()
        first = sauvegarde.copies()[0]
        (DATA / "suivi.json").write_text("{}", encoding="utf-8")
        second = sauvegarde.now()
        self.assertEqual((first / "offres.csv").stat().st_ino, (second / "offres.csv").stat().st_ino)
        self.assertTrue((second / "suivi.json").exists())
        self.assertFalse((first / "suivi.json").exists())
        self.assertTrue(root.exists())

    def test_pieces_leave_old_copies_and_one_off_copies_are_pruned(self):
        root = DATA / "sauvegardes"
        old = (date.today() - timedelta(days=40)).isoformat()
        recent = (date.today() - timedelta(days=2)).isoformat()
        for name in (old, recent):
            (root / name / "pieces").mkdir(parents=True)
            (root / name / "pieces" / "releve.pdf").write_bytes(b"%PDF")
        for n in range(13):
            (root / f"profil-2026-12-01-1200{n:02d}.md").write_text("p", encoding="utf-8")
        sauvegarde.prune()
        self.assertFalse((root / old / "pieces").exists())
        self.assertTrue((root / old).exists())                     # the monthly copy stays
        self.assertTrue((root / recent / "pieces" / "releve.pdf").exists())
        self.assertEqual(len(list(root.glob("profil-*.md"))), sauvegarde.KEEP_FILES)


class Settings(unittest.TestCase):
    def test_old_or_hand_edited_values_are_converted(self):
        r = reglages.normalize(reglages._merge(reglages.DEFAUTS, {
            "periode": {"duree_mois": "4"}, "formation": None, "lieux": "Paris, Lyon", "remuneration_min": "900",
            "loyers": {"Paris": "800", "Lyon": "x"}, "teletravail": "oui"}))
        self.assertEqual(r["periode"]["duree_mois"], 4)
        self.assertEqual(r["formation"], {"ecole": "", "niveau": "", "fin_etudes": False})
        self.assertEqual(r["lieux"], ["Paris", "Lyon"])
        self.assertEqual((r["remuneration_min"], r["loyers"], r["teletravail"]), (900, {"Paris": 800}, True))
        self.assertEqual(reglages.place_of("Lyon 3e", r), "Lyon")
        self.assertTrue(reglages.rules(r))


class Alerts(unittest.TestCase):
    def setUp(self):
        aide.reset()

    def run_alerte(self, result):
        (DATA / "alertes.json").write_text(json.dumps({"vus": {}}), encoding="utf-8")
        with mock.patch.object(alerte, "notify", return_value=result), mock.patch("sys.argv", ["alerte.py"]), \
                mock.patch("builtins.print"):
            alerte.main()
        return json.loads((DATA / "alertes.json").read_text())["vus"]

    def test_a_failed_notification_is_sent_again(self):
        self.assertNotIn("offre:o-1", self.run_alerte(False))       # notify-send failed: try next time
        self.assertIn("offre:o-1", self.run_alerte(True))
        self.assertIn("offre:o-1", self.run_alerte(None))           # not installed: nothing to retry

    def test_the_waiting_process_runs_only_notify_send(self):
        ran = []
        fake = lambda cmd, **_: ran.append(cmd) or mock.Mock(stdout="")    # noqa: E731
        with mock.patch.object(alerte.subprocess, "run", side_effect=fake), \
                mock.patch("sys.argv", ["alerte.py", "--attendre", "o-1", "--", "touch", "/tmp/x"]):
            alerte.main()                                       # a command given on the line is never run
        with mock.patch.object(alerte.subprocess, "run", side_effect=fake):
            self.assertEqual(alerte.wait_for_click("../x", "normal", "t", "b"), 2)   # not a card id
        self.assertEqual([c[0] for c in ran], ["notify-send"])
        self.assertEqual(ran[0][-3:], ["--", "touch", "/tmp/x"])             # words only, after « -- »


if __name__ == "__main__":
    unittest.main()
