"""The words in the resume file named on My materials.

Owns: turning one local file into plain text for the keyword check.
Does not own: the check (`ats.py`) or where the text is kept (the `resume` table).

.txt and .md are read as they are. .docx is a zip holding one XML file, read
with zipfile and ElementTree like the workbook. A .pdf needs `pdftotext`, which
ships with Git for Windows; it is optional, like the local model, and its
absence is an error that says so, never an empty resume.

A file type that is not on the list is refused, never guessed at.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ALLOWED = (".txt", ".md", ".docx", ".pdf")
MAX_BYTES = 5_000_000
MAX_INFLATED = 20_000_000
# Where Git for Windows puts it. A server started outside Git Bash does not
# have this directory on PATH, so `which` alone would miss a tool that is there.
PDFTOTEXT_FALLBACK = Path(r"C:\Program Files\Git\mingw64\bin\pdftotext.exe")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _pdftotext() -> str | None:
    found = shutil.which("pdftotext")
    if found:
        return found
    return str(PDFTOTEXT_FALLBACK) if PDFTOTEXT_FALLBACK.exists() else None


def _docx(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            # The 5 MB limit is on the file as stored. A zip can hold gigabytes
            # in that; the size it will inflate to is in its own directory.
            if z.getinfo("word/document.xml").file_size > MAX_INFLATED:
                raise ValueError(f"{path.name} is too large inside to be a resume")
            root = ElementTree.fromstring(z.read("word/document.xml"))
    # NotImplementedError is a compression zipfile cannot read; RuntimeError is
    # a password. Both were a 500 with a raw Python message.
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError,
            NotImplementedError, RuntimeError) as e:
        raise ValueError(f"{path.name} is not a readable .docx file") from e
    paras = ("".join(t.text or "" for t in p.iter(_W + "t")) for p in root.iter(_W + "p"))
    return "\n".join(p for p in paras if p.strip())


def _pdf(path: Path) -> str:
    exe = _pdftotext()
    if not exe:
        raise ValueError("reading a PDF needs pdftotext, which was not found. Save the "
                         "resume as .docx or .txt, or paste its text")
    try:
        done = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True,
                              timeout=20, check=True)
    except (subprocess.SubprocessError, OSError) as e:
        raise ValueError(f"pdftotext could not read {path.name}") from e
    return done.stdout.decode("utf-8", errors="replace")


def read(path_text: str) -> str:
    """The file's text. Raises ValueError with a sentence the page can show."""
    path = Path(path_text.strip().strip('"'))
    if path.suffix.lower() not in ALLOWED:
        raise ValueError(f"a resume file must end in one of {', '.join(ALLOWED)}; "
                         f"this one ends in '{path.suffix}'")
    if not path.is_file():
        raise ValueError(f"no file at {path}")
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"{path.name} is over {MAX_BYTES // 1_000_000} MB; that is not a resume")
    suffix = path.suffix.lower()
    if suffix == ".docx":
        text = _docx(path)
    elif suffix == ".pdf":
        text = _pdf(path)
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        # A scanned PDF is pictures of words. Empty text is not "an empty resume".
        raise ValueError(f"{path.name} holds no text that can be read; if it is a scan, "
                         "paste the text instead")
    return text
