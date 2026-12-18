"""Scripts of the veille: remarks in the journal, the date of controle.py."""

import json
import unittest

from tests import DATA, aide

import controle  # noqa: E402
import journal  # noqa: E402


class Remarks(unittest.TestCase):
    def setUp(self):
        aide.reset()

    def test_a_known_dead_page_is_a_remark_not_an_error(self):
        journal.main(["debut", "complete"])
        journal.main(["fin", "complete", "--nouvelles", "2", "--remarque", "Exemple : 404", "--remarque", "Autre exemple : 429"])
        run = json.loads((DATA / "journal_veille.json").read_text())["passages"][-1]
        self.assertEqual(run["statut"], "ok")
        self.assertEqual(run["remarques"], ["Exemple : 404", "Autre exemple : 429"])
        self.assertEqual(run["erreurs"], ["Exemple : 404", "Autre exemple : 429"])     # listed by the app as remarks

    def test_a_failure_is_still_an_error(self):
        journal.main(["debut", "express"])
        journal.main(["fin", "express", "--nouvelles", "0", "--erreur", "verifier.py a échoué", "--remarque", "Exemple : 404"])
        run = json.loads((DATA / "journal_veille.json").read_text())["passages"][-1]
        self.assertEqual((run["statut"], run["erreurs"], run["remarques"]), ("erreur", ["verifier.py a échoué", "Exemple : 404"], ["Exemple : 404"]))


    def test_start_makes_the_daily_copy(self):
        import sauvegarde
        sauvegarde._done = None
        journal.main(["debut", "complete"])
        self.assertEqual(len(sauvegarde.copies()), 1)
        self.assertTrue((sauvegarde.copies()[0] / "offres.csv").exists())


class SinceDate(unittest.TestCase):
    def test_iso_date(self):
        self.assertEqual(controle.parse_since(["--depuis", "2026-12-18"]), "2026-12-18")
        self.assertIsNone(controle.parse_since([]))

    def test_other_formats_are_refused(self):
        for bad in (["--depuis", "18/12/2026"], ["--depuis"]):
            with self.assertRaises(SystemExit) as e:
                controle.parse_since(bad)
            self.assertIn("AAAA-MM-JJ", str(e.exception))


if __name__ == "__main__":
    unittest.main()
