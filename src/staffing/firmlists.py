"""Lists of firms from outside the workbook, kept as marks you can see on a firm.

Owns: reading the three lists the owner dropped in `docs/logs_dirs/` on
2026-12-18, and the name key that matches a listed firm to one of yours. Does
not own the table (`db/schema.py` `firm_lists`) or showing a mark
(`routes/companies.py`, `web/js/views/firm.js`).

| Source key | File, sheet | One row is |
|---|---|---|
| `follows` | LinkedIn's `Company Follows.xlsx` | A firm you follow, and the day |
| `opt` | `comp list in USA.xlsx`, "OPT by Major - after Grad" | Employed a major on OPT |
| `by_major` | the same file, sheet "companies by major" | A firm that hires from a major |

A mark is a fact about a list, never an edit to a firm: nothing here touches
`companies`, and a firm on a list that is not one of yours stays in the table
unmatched. Same rule as an exclusion: a list decides what you notice, not what
your firm rows say. No network import; it reads a file you already have.
"""

from __future__ import annotations

import re
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from .importer import _shared_strings, _sheet_rows

SOURCES = ("follows", "opt", "by_major")
# Words that end a firm's name without naming it. "Allegis Group" and "Allegis
# Group, Inc." are one firm; "Group" stays, because "TEK Group" is not "TEK".
SUFFIXES = {"inc", "incorporated", "llc", "l l c", "corp", "corporation", "co", "company",
            "ltd", "limited", "lp", "llp", "plc", "pllc", "the"}
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def name_key(name: str) -> str:
    """Lowercase words with punctuation and a trailing Inc/LLC/Corp removed."""
    words = _NON_ALNUM.sub(" ", name.casefold()).split()
    while words and words[-1] in SUFFIXES:
        words.pop()
    while words and words[0] == "the":
        words.pop(0)
    return " ".join(words)


def followed_on(raw: str) -> str:
    """LinkedIn writes "Wed Mar 04 16:04:04 UTC 2026"; keep the day as
    YYYY-MM-DD. A shape it does not know is kept as written, never blanked."""
    try:
        return datetime.strptime(raw.strip(), "%a %b %d %H:%M:%S UTC %Y").date().isoformat()
    except ValueError:
        return raw.strip()


def _sheets(z: zipfile.ZipFile) -> dict[str, str]:
    """Sheet name to its XML path, through the workbook's relationships."""
    rels = {r.get("Id"): r.get("Target") for r in
            ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).iter(_PKG + "Relationship")}
    out = {}
    for s in ET.fromstring(z.read("xl/workbook.xml")).iter(_M + "sheet"):
        target = rels[s.get(_REL)].lstrip("/")
        out[s.get("name")] = target if target.startswith("xl/") else f"xl/{target}"
    return out


def read(path: Path | str) -> dict[str, list[dict]]:
    """Every list this file holds, by source key. A file that holds none of the
    three shapes is a ValueError: guessing would file a list of people as firms."""
    with zipfile.ZipFile(path) as z:
        shared = _shared_strings(z)
        found: dict[str, list[dict]] = {}
        for sheet, xml in _sheets(z).items():
            rows = [[c.strip() for c in r] for r in _sheet_rows(z, shared, xml)]
            rows = [r for r in rows if any(r)]
            if not rows:
                continue
            head = [h.casefold() for h in rows[0]]
            if head[:2] == ["organization", "followed on"]:
                found["follows"] = [{"name": r[0], "major": "",
                                     "at": followed_on(r[1] if len(r) > 1 else "")}
                                    for r in rows[1:] if r[0]]
            elif sheet.casefold().startswith("opt by major"):
                body = rows[1:] if head[:2] == ["primary_major", "employer_name"] else rows
                found["opt"] = [{"name": r[1], "major": r[0], "at": ""}
                                for r in body if len(r) > 1 and r[1]]
            elif sheet.casefold() == "companies by major":
                found["by_major"] = [{"name": r[1], "major": r[0], "at": ""}
                                     for r in rows if len(r) > 1 and r[1]]
    if not found:
        raise ValueError(f"{Path(path).name}: not LinkedIn's Company Follows export and not "
                         f"the companies-by-major workbook")
    return found


if __name__ == "__main__":
    assert name_key("Allegis Group, Inc.") == name_key("allegis group") == "allegis group"
    assert name_key("The Judge Group") == "judge group"
    assert name_key("TEK Group LLC") == "tek group"            # Group is part of a name
    assert name_key("Co-Op Staffing") == "co op staffing"       # only a TRAILING Co goes
    assert followed_on("Wed Mar 04 16:04:04 UTC 2026") == "2026-03-04"
    assert followed_on("last spring") == "last spring"
    print("firmlists self-check ok")
