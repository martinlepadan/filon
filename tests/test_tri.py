"""The sorting pile: what affinite.py learns from the swipes, and /api/swipe, which writes gouts.json,
suivi.json and offres.csv (and must undo all three)."""

import json
import threading
import unittest

from tests import DATA, aide
from tests.test_api import call

import affinite  # noqa: E402
import server  # noqa: E402

TAGS = {
    "o-1": {"domaine": ["nlp"], "structure": "labo", "nature": "R&D", "secteur": "santé"},
    "o-2": {"domaine": ["nlp"], "structure": "startup", "nature": "R&D", "secteur": "banque"},
    "o-3": {"domaine": ["vision"], "structure": "labo", "nature": "produit", "secteur": "santé"},
    "o-9": {"domaine": ["audio"], "structure": "grand groupe", "nature": "conseil", "secteur": "défense"},
}


def gouts(**swipes):
    return {"exploration": 0.25, "swipes": {k.replace("_", "-"): v for k, v in swipes.items()}}


class Affinite(unittest.TestCase):
    def score(self, g, dim, value):
        return next((t["score"] for t in affinite.compute(g, TAGS)["tags"] if (t["dim"], t["value"]) == (dim, value)), None)

    def test_a_heart_raises_the_values_of_its_tags(self):
        g = gouts(o_1={"choice": "coeur", "reasons": []})
        self.assertGreater(self.score(g, "domaine", "nlp"), 0)
        self.assertGreater(affinite.compute(g, TAGS)["offers"]["o-2"]["evidence"], 0)

    def test_a_no_for_the_topic_lowers_the_topic_only(self):
        g = gouts(o_1={"choice": "non", "reasons": ["sujet"]})
        self.assertLess(self.score(g, "domaine", "nlp"), 0)
        self.assertIsNone(self.score(g, "structure", "labo"))         # the reason names the dimension

    def test_a_practical_no_teaches_little(self):
        practical = self.score(gouts(o_1={"choice": "non", "reasons": ["duree"]}), "domaine", "nlp")
        plain = self.score(gouts(o_1={"choice": "non", "reasons": []}), "domaine", "nlp")
        self.assertLess(plain, practical)
        self.assertLess(practical, 0)

    def test_an_offer_with_unknown_tags_stays_neutral(self):
        g = gouts(o_1={"choice": "coeur", "reasons": []}, o_3={"choice": "oui", "reasons": []})
        res = affinite.compute(g, TAGS)
        self.assertFalse(res["offers"]["o-9"]["known"])
        self.assertIsNone(res["offers"]["o-9"]["percent"])
        self.assertTrue(res["offers"]["o-1"]["known"])
        self.assertGreater(res["offers"]["o-1"]["percent"], 50)

    def test_a_no_to_a_duplicate_teaches_nothing(self):
        g = gouts(o_1={"choice": "non", "reasons": [], "doublon": True})
        self.assertEqual(affinite.compute(g, TAGS)["tags"], [])

    def test_summary_and_refusals(self):
        g = gouts(o_1={"choice": "non", "reasons": ["paie"], "note": "trop peu payé"}, o_2={"choice": "coeur", "reasons": []})
        text = affinite.summary(affinite.compute(g, TAGS), g)
        self.assertIn("Motifs de refus : paie ×1", text)
        self.assertIn("o-1 : « trop peu payé »", text)

    def test_broken_files_give_neutral_tastes(self):
        aide.reset()
        (DATA / "gouts.json").write_text('{"swipes": []}', encoding="utf-8")
        (DATA / "etiquettes.json").write_text('{"offres": ["o-1"]}', encoding="utf-8")
        try:
            self.assertEqual(affinite.load_gouts()["swipes"], {})
            self.assertEqual(affinite.load_tags(), {})
            self.assertIn(str(DATA / "gouts.json"), affinite.ILLISIBLES)
        finally:
            affinite.ILLISIBLES.clear()


class Swipe(unittest.TestCase):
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
        with (DATA / "offres.csv").open("a", encoding="utf-8") as f:
            f.write("3;2026-12-03;Gamma;Stage vision;Rennes;4 mois;;https://jobs.example.com/g/3;4;nouvelle;;\n")

    def tearDown(self):
        affinite.ILLISIBLES.clear()

    def data(self):
        g = json.loads((DATA / "gouts.json").read_text())
        s = json.loads((DATA / "suivi.json").read_text()) if (DATA / "suivi.json").exists() else {"items": {}}
        return g["swipes"], s["items"]

    def statut(self, n):
        return next(r["statut"] for r in server.read_csv(DATA / "offres.csv")[1] if r["id"] == str(n))

    def test_no_on_a_new_card_closes_it(self):
        code, res = call("/api/swipe/o-3", {"choice": "non"})
        self.assertEqual(code, 200)
        swipes, items = self.data()
        self.assertTrue(swipes["o-3"]["closed"])
        self.assertEqual(self.statut(3), "écartée")
        self.assertEqual(items["o-3"]["history"][-1], {"date": swipes["o-3"]["date"], "text": "Écartée au tri", "auto": "tri"})
        self.assertEqual(next(i for i in res["items"] if i["id"] == "o-3")["status"], "clos")

    def test_no_on_a_card_in_progress_does_not_close_it(self):
        call("/api/swipe/o-2", {"choice": "non"})            # o-2 is « à faire »
        swipes, _ = self.data()
        self.assertNotIn("closed", swipes["o-2"])
        self.assertEqual(self.statut(2), "à faire")

    def test_undo_reopens_the_card(self):
        call("/api/item/o-3", {"historyAdd": {"date": "2026-12-10", "text": "Lu l'annonce"}})
        call("/api/swipe/o-3", {"choice": "non"})
        code, res = call("/api/swipe/o-3", {"undo": True})
        self.assertEqual(code, 200)
        swipes, items = self.data()
        self.assertNotIn("o-3", swipes)
        self.assertEqual(self.statut(3), "nouvelle")
        self.assertEqual([h["text"] for h in items["o-3"]["history"]], ["Lu l'annonce"])
        self.assertIsNone(items["o-3"]["closeReason"])
        self.assertEqual(next(i for i in res["items"] if i["id"] == "o-3")["status"], "nouveau")

    def test_undo_of_a_swipe_written_before_the_marker(self):
        """Data of an older Filon: the history line has no « auto » marker, it is the last one."""
        (DATA / "gouts.json").write_text(json.dumps({"swipes": {"o-3": {"choice": "non", "reasons": [], "closed": True}}}))
        (DATA / "suivi.json").write_text(json.dumps({"items": {"o-3": {"history": [
            {"date": "2026-12-01", "text": "Lu"}, {"date": "2026-12-02", "text": "Écartée au tri"}]}}}))
        server.set_csv_status("o-3", "clos", "écartée")
        self.assertEqual(call("/api/swipe/o-3", {"undo": True})[0], 200)
        _, items = self.data()
        self.assertEqual([h["text"] for h in items["o-3"]["history"]], ["Lu"])
        self.assertEqual(self.statut(3), "nouvelle")

    def test_a_second_choice_is_refused(self):
        self.assertEqual(call("/api/swipe/o-3", {"choice": "oui"})[0], 200)
        self.assertEqual(call("/api/swipe/o-3", {"choice": "non"})[0], 400)
        self.assertEqual(call("/api/swipe/o-3", {"choice": "peut-être"})[0], 400)
        self.assertEqual(call("/api/swipe/o-77", {"choice": "oui"})[0], 404)
        self.assertEqual(call("/api/swipe/o-3", {})[0], 400)

    def test_reasons_are_filtered_and_the_note_cut(self):
        call("/api/swipe/o-3", {"choice": "non"})
        code, res = call("/api/swipe/o-3", {"reasons": ["sujet", "inconnue", "paie"], "note": "  trop   loin " + "x" * 400})
        self.assertEqual(code, 200)
        swipes, _ = self.data()
        self.assertEqual(swipes["o-3"]["reasons"], ["sujet", "paie"])
        self.assertTrue(swipes["o-3"]["note"].startswith("trop loin x"))
        self.assertEqual(len(swipes["o-3"]["note"]), 300)
        call("/api/swipe/o-3", {"note": "   "})
        self.assertNotIn("note", self.data()[0]["o-3"])
        self.assertEqual(call("/api/swipe/o-1", {"reasons": ["sujet"]})[0], 400)     # no swipe yet

    def test_reasons_with_the_choice(self):
        self.assertEqual(call("/api/swipe/o-3", {"choice": "non", "reasons": ["lieu", "zut"], "note": " loin "})[0], 200)
        swipes, _ = self.data()
        self.assertEqual((swipes["o-3"]["reasons"], swipes["o-3"]["note"]), (["lieu"], "loin"))

    def test_a_no_to_a_duplicate_is_marked(self):
        with (DATA / "offres.csv").open("a", encoding="utf-8") as f:
            f.write("4;2026-12-04;Gamma;Stage vision;Rennes;4 mois;;https://autre.example/4;4;nouvelle;;\n")
        call("/api/swipe/o-4", {"choice": "non"})
        call("/api/swipe/o-1", {"choice": "non"})
        swipes, _ = self.data()
        self.assertTrue(swipes["o-4"]["doublon"])        # same structure, same title as o-3
        self.assertNotIn("doublon", swipes["o-1"])


if __name__ == "__main__":
    unittest.main()
