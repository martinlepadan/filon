"""The hook .claude/hooks/garde-fichiers.py: a protected folder stays out of reach, the project does not."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "garde-fichiers.py"


class Garde(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "perso"            # holds personal papers…
        self.project = self.root / "stage" / "filon"                    # …and, inside, the project
        (self.project / ".claude").mkdir(parents=True)
        (Path(self.tmp.name) / "dl").mkdir()
        (self.project / "app").mkdir()
        (self.root / "stage" / "carte.pdf").write_text("x")
        (self.project / ".claude" / "dossiers-proteges.txt").write_text(f"# commentaire\n{self.root}\n")

    def tearDown(self):
        self.tmp.cleanup()

    def refused(self, tool, **args):
        out = subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True,
                             input=json.dumps({"tool_name": tool, "tool_input": args, "cwd": str(self.project)}),
                             env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.project)})
        self.assertIn(out.returncode, (0, 2), out.stderr)
        return out.returncode == 2 and "Dossier protégé" in out.stderr

    def test_project_is_free(self):
        for cmd in ["ls app", f"cat {self.project}/app/x.py", "grep -rn foo app", "python3 app/entreprises.py --json", "git status",
                    f"cd {self.tmp.name}/dl && python3 {self.tmp.name}/txt.py page.html"]:
            self.assertFalse(self.refused("Bash", command=cmd), cmd)
        self.assertFalse(self.refused("Read", file_path=str(self.project / "app" / "x.py")))
        self.assertFalse(self.refused("Grep", pattern="x", path="app"))

    def test_protected_folders_are_refused(self):
        for cmd in ["cat ../carte.pdf", "cd .. && ls", f"ls {self.root}/stage", f"cat {self.root}/stage/*.pdf",
                    f"python3 -c \"open('{self.root}/stage/carte.pdf')\"", f"cat {self.project}/../carte.pdf",
                    f"grep -r passeport {self.root.parent}", "cd app && cat ../../carte.pdf",
                    "cd /pas/de/dossier; cat ../carte.pdf", "cd /tmp || cat ../carte.pdf", "cd /tmp | cat ../carte.pdf",
                    'echo "x; cd /tmp ;" ; cat ../carte.pdf', "(cd /tmp); cat ../carte.pdf", "cd /tmp & cat ../carte.pdf",
                    'echo "a\nb"; cat ../carte.pdf', "echo a#; cat ../carte.pdf", "(cd donnees && cat pieces/cv.pdf)",
                    "echo l'app; cd /tmp; cat ../carte.pdf", "cd donnees | cat pieces/cv.pdf",
                    "false && cd /tmp; cat ../carte.pdf", "if false; then\ncd /tmp\nfi\ncat ../carte.pdf",
                    "cat <<FIN\ncd /tmp\nFIN\ncat ../carte.pdf", "cat '../carte.pdf", "cd /tmp /usr; cat ../carte.pdf",
                    "cd /tmp -x && cat ../carte.pdf", "cd /tmp && cat ../carte.pdf",   # a cd never drops the start folder
                    "; ".join(["cd a b c d e f"] * 12) + "; ls",                                  # too many folders: refused
"cd tmp && cat ../carte.pdf", "cd /tmp; cat ../carte.pdf",
                    "cat donnees/pieces/cv.pdf", "ls donnees/sauvegardes"]:
            self.assertTrue(self.refused("Bash", command=cmd), cmd)
        self.assertTrue(self.refused("Read", file_path=str(self.root / "stage" / "sous" / "photo.png")))
        self.assertTrue(self.refused("Read", file_path=str(self.project / "donnees" / "pieces" / "a.pdf")))
        self.assertTrue(self.refused("Glob", pattern="**/*.pdf", path=str(self.root)))
        self.assertTrue(self.refused("Grep", pattern="x", path=".."))


if __name__ == "__main__":
    unittest.main()
