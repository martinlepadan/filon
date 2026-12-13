"""Backups, the veille journal, the CV text."""

import json
import unittest

from tests import DATA, aide

import cv  # noqa: E402
import journal  # noqa: E402
import sauvegarde  # noqa: E402
import server  # noqa: E402


class Backups(unittest.TestCase):
    def setUp(self):
        aide.reset()

    def test_daily_once(self):
        first = sauvegarde.daily()
        self.assertIsNotNone(first)
        self.assertIsNone(sauvegarde.daily())
        self.assertFalse((first / "sauvegardes").exists())     # copies are never copied

    def test_prune_keeps_recent_days_and_one_per_month(self):
        root = DATA / "sauvegardes"
        days = [f"2026-{m:02d}-{d:02d}" for m in range(1, 13) for d in (1, 15)]
        for name in days:
            (root / name).mkdir(parents=True)
        sauvegarde.prune()
        kept = sorted(p.name for p in root.iterdir())
        self.assertTrue(set(days[-sauvegarde.KEEP_DAYS:]) <= set(kept))
        self.assertNotIn("2026-01-01", kept)
        self.assertLessEqual(len(kept), sauvegarde.KEEP_DAYS + sauvegarde.KEEP_MONTHS)

    def test_cv_text_is_copied_not_the_file(self):
        (DATA / "cv").mkdir()
        (DATA / "cv" / "cv.txt").write_text("Python", encoding="utf-8")
        (DATA / "cv" / "cv.pdf").write_bytes(b"%PDF-1.4")
        copy = sauvegarde.daily()
        self.assertEqual((copy / "cv" / "cv.txt").read_text(), "Python")
        self.assertFalse((copy / "cv" / "cv.pdf").exists())

    def test_timed_copies_do_not_push_days_out(self):
        root = DATA / "sauvegardes"
        days = [f"2026-12-{d:02d}" for d in range(1, 15)]
        for name in days + [f"2026-12-14-1200{s:02d}" for s in range(8)]:
            (root / name).mkdir(parents=True)
        sauvegarde.prune()
        kept = {p.name for p in root.iterdir()}
        self.assertTrue(set(days) <= kept)
        self.assertEqual(len(kept - set(days)), sauvegarde.KEEP_TIMED)

    def test_restore_keeps_the_current_state(self):
        sauvegarde.daily()
        (DATA / "offres.csv").write_text("cassé", encoding="utf-8")
        name = sauvegarde.copies()[0].name
        before = sauvegarde.restore(name)
        self.assertIn("Stage NLP", (DATA / "offres.csv").read_text())
        self.assertEqual((before / "offres.csv").read_text(), "cassé")


class VeilleJournal(unittest.TestCase):
    def setUp(self):
        aide.reset()

    def test_start_then_finish(self):
        journal.start("complete")
        journal.finish("complete", 3, [])
        runs = json.loads((DATA / "journal_veille.json").read_text())["passages"]
        self.assertEqual(len(runs), 1)
        self.assertEqual((runs[0]["statut"], runs[0]["nouvelles"]), ("ok", 3))

    def test_error_and_cli(self):
        journal.main(["debut", "express"])
        journal.main(["fin", "express", "--nouvelles", "0", "--erreur", "site   en panne"])
        run = json.loads((DATA / "journal_veille.json").read_text())["passages"][-1]
        self.assertEqual((run["statut"], run["erreurs"]), ("erreur", ["site en panne"]))

    def test_seen_by_the_app(self):
        journal.start("complete")
        self.assertEqual(server.state()["veille"]["passages"][-1]["statut"], "en cours")


class CvText(unittest.TestCase):
    def test_skills(self):
        found = cv.skills_in("Python, PyTorch, R&D, Docker. C++ et un peu de RStudio, R.", server.CANON)
        self.assertTrue({"Python", "PyTorch", "Docker", "C, C++", "R"} <= set(found))
        self.assertNotIn("R", cv.skills_in("Équipe R&D", server.CANON))

    def test_tidy(self):
        self.assertEqual(cv.tidy("a\r\n\n\n\nb   \f"), "a\n\nb\n")


if __name__ == "__main__":
    unittest.main()


class Demo(unittest.TestCase):
    def test_demo_fills_an_empty_folder_and_nothing_else(self):
        import os
        import subprocess
        import sys
        import tempfile
        from pathlib import Path
        script = Path(__file__).resolve().parent.parent / "app" / "demo.py"
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "FILON_DATA": d}
            self.assertEqual(subprocess.run([sys.executable, str(script)], env=env, capture_output=True).returncode, 0)
            self.assertIn("Quillon Labs", (Path(d) / "offres.csv").read_text(encoding="utf-8"))
            again = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True)
            self.assertNotEqual(again.returncode, 0)          # a folder with offers is never written over
            code = ("import server, json; s = server.state(); "
                    "print(len(s['items']), len(s['fiches']), s['periode'])")
            out = subprocess.run([sys.executable, "-c", code], env=env, cwd=script.parent, capture_output=True, text=True)
            self.assertEqual(out.stdout.strip(), "13 8 4 mois, de mai à août 2027")
