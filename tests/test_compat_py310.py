"""Filon runs on Python 3.10 (README, install.sh): no syntax that only 3.12 accepts.

Python 3.12 (PEP 701) lets an f-string reuse its own quote inside a replacement field; 3.10 and 3.11
stop the string there. On 3.12 and later the tokenizer shows it; on older versions compiling is enough.
"""

import io
import tokenize
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "rRbBfFuU"


def _quote(token: str) -> str:
    body = token.lstrip(PREFIX)
    return body[:3] if body[:3] in ('"""', "'''") else body[:1]


def nested_quotes(source: str) -> list[int]:
    """Lines where a string inside an f-string uses the quote of an enclosing f-string."""
    if not hasattr(tokenize, "FSTRING_START"):
        return []
    bad, open_quotes = [], []
    for t in tokenize.generate_tokens(io.StringIO(source).readline):
        if t.type == tokenize.FSTRING_START:
            q = _quote(t.string)
            if any(q[0] == o[0] for o in open_quotes):
                bad.append(t.start[0])
            open_quotes.append(q)
        elif t.type == tokenize.FSTRING_END:
            open_quotes.pop()
        elif t.type == tokenize.STRING and open_quotes and any(_quote(t.string)[0] == o[0] for o in open_quotes):
            bad.append(t.start[0])
    return bad


class Python310(unittest.TestCase):
    def files(self):
        return sorted([*ROOT.glob("app/*.py"), *ROOT.glob("tests/*.py"), *ROOT.glob("*.py")])

    def test_every_file_compiles(self):
        for p in self.files():
            compile(p.read_text(encoding="utf-8"), str(p), "exec")

    def test_no_quote_reused_inside_an_f_string(self):
        for p in self.files():
            self.assertEqual(nested_quotes(p.read_text(encoding="utf-8")), [], p.name)

    def test_the_check_sees_the_problem(self):
        if not hasattr(tokenize, "FSTRING_START"):
            self.skipTest("tokenizer before Python 3.12")
        self.assertEqual(nested_quotes('x = f"{"s" * 2}"\n'), [1])
        self.assertEqual(nested_quotes("x = f\"{'s' * 2}\"\n"), [])


if __name__ == "__main__":
    unittest.main()
