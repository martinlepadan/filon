"""app/ajouter_offres.py (the veille's way to add offers) and app/verrou.py (the lock it shares with the app)."""

import csv
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

from tests import DATA

import verrou  # noqa: E402

APP = Path(__file__).resolve().parent.parent / "app"
SCRIPT = APP / "ajouter_offres.py"
HEADER = "id;date_vue;structure;intitule;lieu;duree;date_limite;url;note;statut;projet_a_mettre_en_avant;notes\n"
OFFRES = DATA / "offres.csv"


def run(*args, stdin=None):
    r = subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin, capture_output=True, text=True,
                       env={**os.environ, "FILON_DATA": str(DATA)}, timeout=60)
    return r.returncode, r.stdout, r.stderr


def rows():
    with OFFRES.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def offer(n, **kw):
    return {"structure": f"Org {n}", "intitule": f"Stage {n}", "url": f"https://jobs.example.com/{n}", **kw}


class AjouterOffres(unittest.TestCase):
    def setUp(self):
        for p in DATA.iterdir():
            if p.is_file():
                p.unlink()
        OFFRES.write_text(HEADER + "1;2026-12-01;Alpha;Stage NLP;Paris;6 mois;;https://jobs.example.com/1;5;envoyé;;Notes ; avec point-virgule\n",
                          encoding="utf-8")

    def write_json(self, data, name="in.json"):
        p = DATA / name
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return str(p)

    def test_adds_with_next_ids_and_skips_known_urls(self):
        code, out, err = run(self.write_json([offer(1), offer(2, note=4), offer(3), offer(2)]))
        self.assertEqual(code, 0, err)
        self.assertIn("ajoutée o-2 https://jobs.example.com/2", out)
        self.assertIn("ajoutée o-3 https://jobs.example.com/3", out)
        self.assertIn("doublon o-1 https://jobs.example.com/1", out)
        self.assertIn("doublon o-2 https://jobs.example.com/2", out)     # twice in the same list
        r = rows()
        self.assertEqual([x["id"] for x in r], ["1", "2", "3"])
        self.assertEqual(r[0]["statut"], "envoyé")                      # existing rows untouched
        self.assertEqual(r[0]["notes"], "Notes ; avec point-virgule")
        self.assertEqual((r[1]["statut"], r[1]["note"]), ("nouvelle", "4"))
        self.assertRegex(r[1]["date_vue"], r"^\d{4}-\d{2}-\d{2}$")

    def test_url_variants_are_the_same_ad(self):
        code, out, _ = run(self.write_json([offer(9, url="HTTPS://Jobs.Example.com/1/#apply")]))
        self.assertEqual(code, 0)
        self.assertIn("doublon o-1", out)
        self.assertEqual(len(rows()), 1)

    def test_json_output_and_stdin(self):
        code, out, _ = run("-", "--json", stdin=json.dumps([offer(5)]))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["ajoutees"][0]["id"], "o-2")

    def test_bad_input_writes_nothing(self):
        before = OFFRES.read_text(encoding="utf-8")
        for data in ([offer(2), {"structure": "Sans titre"}], [offer(2, id=7)], [offer(2, salaire="1 000 €")], {"a": 1},
                     [offer(2, note="9")], [offer(2, lieu=["Paris"])]):
            code, _, err = run(self.write_json(data))
            self.assertEqual(code, 1, data)
            self.assertIn("Erreur", err)
        self.assertEqual(OFFRES.read_text(encoding="utf-8"), before)

    def test_reads_a_spreadsheet_file(self):
        # saved by a spreadsheet: BOM, « , » separator; rewritten with « ; », nothing lost
        OFFRES.write_text("﻿" + HEADER.replace(";", ",") + '1,2026-12-01,Alpha,Stage,Paris,,,https://x/1,,envoyé,,"a, b"\n',
                          encoding="utf-8")
        code, out, err = run(self.write_json([offer(2)]))
        self.assertEqual(code, 0, err)
        r = rows()
        self.assertEqual([x["id"] for x in r], ["1", "2"])
        self.assertEqual(r[0]["notes"], "a, b")
        self.assertFalse(OFFRES.read_text(encoding="utf-8").startswith("﻿"))

    def test_short_and_long_rows_lose_nothing(self):
        OFFRES.write_text(HEADER + "1;2026-12-01;Alpha\n2;2026-12-01;Beta;Stage;Lyon;;;https://x/2;;nouvelle;;Éthique ✅ : ok; 1 500 €/mois\n",
                          encoding="utf-8")
        code, _, err = run(self.write_json([offer(3)]))
        self.assertEqual(code, 0, err)
        r = rows()
        self.assertEqual(r[0]["structure"], "Alpha")
        self.assertEqual(r[0]["notes"], "")
        self.assertEqual(r[1]["notes"], "Éthique ✅ : ok; 1 500 €/mois")

    def test_update_fields(self):
        code, out, err = run("--maj", "o-1", "statut=relancé", "notes+=Aussi publiée sur hellowork (2026-12-18).")
        self.assertEqual(code, 0, err)
        self.assertIn("modifiée o-1 : statut, notes", out)
        r = rows()[0]
        self.assertEqual(r["statut"], "relancé")
        self.assertEqual(r["notes"], "Notes ; avec point-virgule Aussi publiée sur hellowork (2026-12-18).")
        self.assertEqual(run("--maj", "1", "note=3")[0], 0)
        self.assertEqual(rows()[0]["note"], "3")

    def test_update_refusals(self):
        self.assertEqual(run("--maj", "o-7", "statut=clos")[0], 1)            # unknown offer
        self.assertEqual(run("--maj", "o-1", "id=4")[0], 1)
        self.assertEqual(run("--maj", "o-1", "salaire=4")[0], 1)
        self.assertEqual(run("--maj", "o-1", "statut")[0], 1)
        OFFRES.write_text(HEADER + "1;;A;S;;;;;;nouvelle;;\n1;;B;T;;;;;;nouvelle;;\n", encoding="utf-8")
        code, _, err = run("--maj", "o-1", "statut=clos")                    # duplicated id: never two rows at once
        self.assertEqual(code, 1)
        self.assertIn("2 fois", err)
        self.assertEqual([x["statut"] for x in rows()], ["nouvelle", "nouvelle"])

    def test_essai_writes_nothing(self):
        before = OFFRES.read_text(encoding="utf-8")
        code, out, _ = run(self.write_json([offer(2)]), "--essai")
        self.assertEqual(code, 0)
        self.assertIn("à ajouter o-2", out)
        self.assertEqual(OFFRES.read_text(encoding="utf-8"), before)

    def test_concurrent_runs_never_share_an_id(self):
        files = [self.write_json([offer(1000 + 100 * k + i) for i in range(5)], f"in{k}.json") for k in range(4)]
        procs = [subprocess.Popen([sys.executable, str(SCRIPT), f], env={**os.environ, "FILON_DATA": str(DATA)},
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) for f in files]
        for p in procs:
            self.assertEqual(p.wait(timeout=60), 0, p.stderr.read())
        ids = [x["id"] for x in rows()]
        self.assertEqual(len(ids), 21)
        self.assertEqual(sorted(ids, key=int), [str(n) for n in range(1, 22)])

    def test_waits_for_the_app_and_keeps_its_change(self):
        """The app holds the lock during a read-modify-write: the script waits, then reads the new file."""
        done = threading.Event()

        def app_writes():
            with verrou.verrou():
                text = OFFRES.read_text(encoding="utf-8")
                time.sleep(0.6)
                OFFRES.write_text(text.replace(";envoyé;", ";relancé;"), encoding="utf-8")
            done.set()
        t = threading.Thread(target=app_writes)
        t.start()
        time.sleep(0.1)
        code, out, err = run(self.write_json([offer(2)]))
        t.join()
        self.assertTrue(done.is_set())
        self.assertEqual(code, 0, err)
        self.assertEqual([x["statut"] for x in rows()], ["relancé", "nouvelle"])

    def test_busy_lock_gives_up(self):
        old = verrou.TIMEOUT
        try:
            with verrou.verrou():
                r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import verrou\n"
                                    "try:\n  with verrou.verrou(timeout=0.3): pass\nexcept verrou.VerrouOccupe: sys.exit(3)",
                                    str(APP)], env={**os.environ, "FILON_DATA": str(DATA)}, timeout=30)
                self.assertEqual(r.returncode, 3)
        finally:
            verrou.TIMEOUT = old

    def test_lock_is_reentrant_in_one_thread(self):
        with verrou.verrou():
            with verrou.verrou(timeout=0.5):
                pass
        with verrou.verrou(timeout=0.5):      # released for real
            pass

    def test_verrous_object(self):
        lock = verrou.Verrous(threading.Lock())
        with lock:
            pass
        self.assertTrue(lock.acquire())
        lock.release()


if __name__ == "__main__":
    unittest.main()
