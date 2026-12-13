"""Tests of Filon. They run on a temporary data folder, never on the real one:

  python3 -m unittest discover -s tests -t . -v
"""

import atexit
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path

# set before anything of app/ is imported: chemins.py reads them once
_TMP = tempfile.mkdtemp(prefix="filon-tests-")
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
os.environ["FILON_DATA"] = _TMP
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    os.environ["VEILLE_PORT"] = str(s.getsockname()[1])
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

DATA = Path(_TMP)
