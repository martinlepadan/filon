"""The CV given at setup: the file as uploaded, and its text in cv/cv.txt (what the veille reads).

Text extraction uses only the standard library, plus pdftotext (poppler) for PDFs when it is installed.
When it is not, the person pastes the text: the setup screen says so.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import zipfile
from datetime import datetime
from pathlib import Path

from affinite import write_text_atomic
from chemins import CV_DIR

MAX_BYTES = 15 * 1024 * 1024
KINDS = {".pdf", ".docx", ".odt", ".txt", ".md"}
TEXT = CV_DIR / "cv.txt"


def original() -> Path | None:
    return next((p for p in sorted(CV_DIR.glob("cv.*")) if p.suffix.lower() in KINDS - {".txt"}), None) if CV_DIR.exists() else None


def text() -> str:
    return TEXT.read_text(encoding="utf-8") if TEXT.exists() else ""


def info() -> dict:
    o = original()
    return {
        "fichier": f"cv/{o.name}" if o else None,
        "texte_present": bool(text().strip()),
        "modifie_le": datetime.fromtimestamp(TEXT.stat().st_mtime).isoformat(timespec="seconds") if TEXT.exists() else None,
        "pdftotext": bool(shutil.which("pdftotext")),
    }


def _xml_text(data: bytes, para_tag: str) -> str:
    xml = data.decode("utf-8", "replace")
    xml = re.sub(rf"</{para_tag}>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    return re.sub(r"&(amp|lt|gt|quot|apos);", lambda m: {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}[m[1]], xml)


def extract(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".txt", ".md"):
        return path.read_bytes().decode("utf-8", "replace")
    if ext == ".pdf":
        if not shutil.which("pdftotext"):
            return ""
        try:
            r = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"], capture_output=True, timeout=60)
        except (subprocess.TimeoutExpired, OSError):
            return ""
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""
    try:
        with zipfile.ZipFile(path) as z:
            if ext == ".docx":
                return _xml_text(z.read("word/document.xml"), "w:p")
            if ext == ".odt":
                return _xml_text(z.read("content.xml"), "text:p")
    except (zipfile.BadZipFile, KeyError):
        return ""
    return ""


def tidy(t: str) -> str:
    lines = [re.sub(r"[ \t]{3,}", "   ", ln.rstrip()) for ln in t.replace("\r", "").replace("\f", "\n").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"


def save_upload(name: str, data: bytes) -> tuple[dict | None, str | None]:
    ext = Path(name).suffix.lower()
    if ext not in KINDS:
        return None, "format non pris en charge (PDF, DOCX, ODT, TXT ou MD)"
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        return None, "ce fichier n'est pas un PDF valide"
    if ext in (".docx", ".odt") and not data.startswith(b"PK"):
        return None, "ce fichier n'est pas un document valide"
    CV_DIR.mkdir(parents=True, exist_ok=True)
    for old in CV_DIR.glob("cv.*"):
        if old.suffix.lower() in KINDS - {".txt"}:
            old.unlink()
    dest = CV_DIR / f"cv{ext}"
    write_text_atomic(dest, data)
    found = tidy(extract(dest)) if ext not in (".txt", ".md") else tidy(data.decode("utf-8", "replace"))
    if found.strip():
        write_text_atomic(TEXT, found)
    elif TEXT.exists() and TEXT.read_text(encoding="utf-8").strip():
        # the old text belongs to the old CV: keep a copy, and let the setup ask for the new one
        import sauvegarde
        sauvegarde.keep_copy(TEXT)
        write_text_atomic(TEXT, "")
    return info(), None


def save_text(t: str) -> None:
    CV_DIR.mkdir(parents=True, exist_ok=True)
    write_text_atomic(TEXT, tidy(t) if t.strip() else "")


def skills_found(t: str, canon: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """[(tool of the stats view (server.CANON), the word as written)]. Ambiguous one-letter names are left out."""
    if not t:
        return []
    out = []
    for name, pat in canon:
        if name in ("R", "C, C++", "Agents LLM", "Cloud", "Optimisation", "Statistiques", "Audio, signal"):
            continue
        m = re.search(pat.replace("^", r"\b").replace("$", r"\b"), t, re.I)
        if m:
            word = re.search(r"[\w+#.-]*" + re.escape(m[0]) + r"[\w+#-]*", t, re.I)
            out.append((name, word[0] if word else m[0]))
    m = re.search(r"(?<![\w+])C\+\+", t)
    if m:
        out.append(("C, C++", m[0]))
    if re.search(r"\bR\b(?! ?&)", t) and re.search(r"\b(RStudio|tidyverse|ggplot|langage R|R,|, R\b)", t):
        out.append(("R", "R"))
    return out


def skills_in(t: str, canon: list[tuple[str, str]]) -> list[str]:
    """Tools of the stats view (server.CANON) that the CV names."""
    return [name for name, _ in skills_found(t, canon)]
