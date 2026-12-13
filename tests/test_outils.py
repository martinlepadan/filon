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
