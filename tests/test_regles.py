"""Reading offers: pay, notes, the flags built from the settings, duplicates."""

import unittest

from tests import aide  # noqa: F401  (sets the data folder first)

import reglages  # noqa: E402
import server  # noqa: E402


class Pay(unittest.TestCase):
    def test_amounts(self):
        self.assertEqual(server.parse_pay("1 200 €/mois brut"), (1200, 1200))
        self.assertEqual(server.parse_pay("entre 1000 et rien", "1\xa0100 – 1\xa0300 €"), (1100, 1300))
        self.assertEqual(server.parse_pay("36 000 € par an"), (3000, 3000))
        self.assertEqual(server.parse_pay("Rémunération inconnue"), (None, None))

    def test_label(self):
        self.assertEqual(server.pay_label(None, None), "inconnue")
        self.assertEqual(server.pay_label(1100, 1300), "1\xa0100 – 1\xa0300 €")


class Notes(unittest.TestCase):
    def test_ethics_and_unknown_pay_are_split_out(self):
        ethics, rest = server.split_notes("Éthique ⚠ : défense, à examiner. Rémunération inconnue. Bac+5 demandé.")
        self.assertEqual(ethics["mark"], "⚠")
        self.assertEqual(rest, "Bac+5 demandé.")

    def test_pay_after_ethics_stays_out_of_it(self):
        ethics, rest = server.split_notes("Éthique ✅ : recherche publique. 1 400 €/mois. Durée à négocier.")
        self.assertEqual(ethics["text"], "recherche publique")
        self.assertEqual(rest, "Durée à négocier.")         # the amount is in the pay fact


class Dates(unittest.TestCase):
    def test_only_days_that_exist(self):
        self.assertEqual(server.parse_date(" 2027-02-28 "), "2027-02-28")
        self.assertIsNone(server.parse_date("2027-02-30"))
        self.assertIsNone(server.parse_date("2026-13-01"))
        self.assertIsNone(server.parse_date("bientôt"))


class Flags(unittest.TestCase):
    def setUp(self):
        self.settings = reglages._merge(reglages.DEFAUTS, aide.REGLAGES)
        self.rules = reglages.rules(self.settings)

    def flags(self, text, pay=None, settings=None):
        rules = reglages.rules(settings) if settings else self.rules
        return server.flags(text, text, pay, None, rules)

    def test_longer_than_wanted(self):
        self.assertIn("duree", self.flags("Stage de 6 mois"))
        self.assertNotIn("duree", self.flags("Stage de 4 à 6 mois"))
        self.assertNotIn("duree", self.flags("4 mois"))

    def test_starts_too_early(self):
        self.assertIn("dates", self.flags("Début en mars 2027"))
        self.assertNotIn("dates", self.flags("Début en mai 2027"))
        self.assertNotIn("dates", self.flags("Début 2027"))      # too vague to say
        self.assertNotIn("dates", self.flags("Début mars 2028"))  # a later year is not too early
        self.assertIn("dates", self.flags("Dès février, pour 4 mois"))

    def test_level(self):
        self.assertIn("niveau", self.flags("Stage de fin d'études, M2"))
        self.assertNotIn("niveau", self.flags("Stage de fin d'études ou M1 accepté"))
        last_year = reglages._merge(reglages.DEFAUTS, {**aide.REGLAGES, "formation": {"fin_etudes": True}})
        self.assertNotIn("niveau", self.flags("Stage de fin d'études, M2", settings=last_year))

    def test_pay_threshold(self):
        self.assertIn("paie", self.flags("", pay=900))
        self.assertNotIn("paie", self.flags("", pay=1000))
        no_min = reglages._merge(reglages.DEFAUTS, {**aide.REGLAGES, "remuneration_min": None})
        self.assertNotIn("paie", self.flags("", pay=500, settings=no_min))

    def test_no_settings_flags_nothing_personal(self):
        rules = reglages.rules(reglages.DEFAUTS)
        self.assertEqual(server.flags("6 mois, début mars, M2", "6 mois, début mars, M2", 500, None, rules), [])


class Settings(unittest.TestCase):
    def test_period(self):
        self.assertEqual(reglages.months_between("2027-05", "2027-08"), 4)
        r = reglages._merge(reglages.DEFAUTS, aide.REGLAGES)
        self.assertEqual(reglages.period_label(r), "4 mois, de mai à août 2027")
        r["periode"].update(debut="2027-04", fin="2027-09", duree_mois=6)
        self.assertEqual(reglages.period_label(r), "6 mois, d’avril à septembre 2027")

    def test_clean_refuses_bad_input(self):
        self.assertIsNotNone(reglages.clean({"periode": {"debut": "mai"}})[1])
        self.assertIsNotNone(reglages.clean({"periode": {"debut": "2027-08", "fin": "2027-05"}})[1])
        self.assertIsNotNone(reglages.clean({"remuneration_min": "beaucoup"})[1])
        r, err = reglages.clean({"periode": {"debut": "2027-05", "fin": "2027-08"}, "lieux": "Paris, Rennes", "inconnu": 1})
        self.assertIsNone(err)
        self.assertEqual(r["periode"]["duree_mois"], 4)
        self.assertEqual(r["lieux"], ["Paris", "Rennes"])
        self.assertNotIn("inconnu", r)

    def test_place(self):
        r = reglages._merge(reglages.DEFAUTS, aide.REGLAGES)
        self.assertEqual(reglages.place_of("Paris 9e, télétravail partiel", r), "Paris")
        self.assertIsNone(reglages.place_of("Lyon", r))

    def test_profile_text(self):
        text = reglages.profil_markdown(reglages._merge(reglages.DEFAUTS, aide.REGLAGES))
        self.assertIn("au moins 1000 € par mois", text)
        self.assertIn("4 mois, de mai à août 2027", text)

    def test_rewritten_profile_keeps_what_was_added(self):
        import copy
        before = reglages._merge(reglages.DEFAUTS, aide.REGLAGES)
        after = copy.deepcopy(before)
        after["lieux"] = after["lieux"] + ["Lyon"]
        lines = reglages.profil_markdown(before).splitlines()
        lieux = next(k for k, x in enumerate(lines) if x.startswith("- **Lieux :**"))
        lines.insert(lieux + 1, "  - Saclay compte comme Paris.")                       # under a line whose value changes
        cv_at = lines.index("## CV")
        lines[cv_at:cv_at] = ["## Contacts directs", "- Des chercheurs, pas des RH.", ""]  # a whole section
        lines.append("- Une ligne ajoutée tout à la fin.")
        current = "\n".join(lines) + "\n"
        self.assertEqual(reglages.merge_profil(current, before, before), current)      # nothing changed: same text
        out = reglages.merge_profil(current, before, after).splitlines()
        lieux = next(k for k, x in enumerate(out) if x.startswith("- **Lieux :**"))
        self.assertIn("Lyon", out[lieux])                                               # the settings win…
        self.assertEqual(out[lieux + 1], "  - Saclay compte comme Paris.")             # …the additions stay in place
        self.assertEqual(out[out.index("## Contacts directs") - 1], "")
        self.assertLess(out.index("## Contacts directs"), out.index("## CV"))
        self.assertEqual(out[-1], "- Une ligne ajoutée tout à la fin.")
        self.assertNotIn("\n\n\n", "\n".join(out))                                       # never two blank lines


class Duplicates(unittest.TestCase):
    def item(self, id_, title, org="alpha", url=""):
        return {"id": id_, "kind": "offre", "title": title, "orgKey": org, "url": url}

    def test_same_title_same_org(self):
        items = [self.item("o-1", "Stage NLP (H/F)"), self.item("o-2", "Stage NLP"), self.item("o-3", "Stage NLP", org="beta")]
        server.find_duplicates(items)
        self.assertEqual(items[0]["doublons"], ["o-2"])
        self.assertEqual(items[2]["doublons"], [])

    def test_same_link(self):
        items = [self.item("o-1", "A", url="https://x.com/job/1?src=li"), self.item("o-2", "B", org="z", url="https://x.com/job/1")]
        server.find_duplicates(items)
        self.assertEqual(items[1]["doublons"], ["o-1"])

    def test_close_but_different(self):
        items = [self.item("o-1", "AI Scientist (Internship, Masters or PhD)"), self.item("o-2", "AI Scientist - Physics Models (Internship)")]
        server.find_duplicates(items)
        self.assertEqual(items[0]["doublons"], [])


if __name__ == "__main__":
    unittest.main()
