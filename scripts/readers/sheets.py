"""Reading a spreadsheet: .xlsx (stdlib zipfile + ElementTree) and .csv.

Yields (sheet name, header, rows); `crm_ingest.load_all` turns each row into
a `Record`. Does not normalise a value — that is `rows.py`.
"""

from __future__ import annotations

import csv
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree as ET

from rows import FIELD_ALIASES, NS, norm_header


def _col_letters(ref: str) -> str:
    return "".join(c for c in ref if c.isalpha())


def read_xlsx(path: Path) -> Iterator[tuple[str, list[str], list[list[str]]]]:
    """Every sheet as (sheet name, header, rows).

    Cells are placed by their column letter, not by their order in the XML. A
    sparse row omits empty cells entirely, so reading them positionally shifts
    every value after the first gap into the wrong column — which silently
    files phone numbers as titles.
    """
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            t = ET.fromstring(z.read("xl/sharedStrings.xml"))
            shared = ["".join(n.itertext()) for n in t.findall(f"{NS}si")]
        for sheet in sorted(n for n in names
                            if re.match(r"xl/worksheets/sheet\d+\.xml$", n)):
            tree = ET.fromstring(z.read(sheet))
            grid: list[dict[str, str]] = []
            for row in tree.findall(f".//{NS}row"):
                cells: dict[str, str] = {}
                for c in row.findall(f"{NS}c"):
                    v = c.find(f"{NS}v")
                    isn = c.find(f"{NS}is")
                    if isn is not None:
                        txt = "".join(isn.itertext())
                    elif v is None or v.text is None:
                        txt = ""
                    elif c.get("t") == "s" and v.text.isdigit():
                        txt = shared[int(v.text)]
                    else:
                        txt = v.text
                    cells[_col_letters(c.get("r", ""))] = txt.strip()
                grid.append(cells)
            if not grid:
                continue
            header_i = _find_header(grid)
            if header_i is None:
                continue
            cols = sorted(grid[header_i], key=lambda k: (len(k), k))
            header = [grid[header_i].get(c, "") for c in cols]
            rows = [[g.get(c, "") for c in cols] for g in grid[header_i + 1:]]
            yield sheet.split("/")[-1], header, rows


def _find_header(grid: list[dict[str, str]]) -> int | None:
    """The first row in the top five that names at least two known fields.

    Several of these files open with a title row or a blank one — the same
    trap `importer.py` hit on the staffing workbook. A fixed offset reads the
    title as the header and imports nothing.
    """
    for i, row in enumerate(grid[:5]):
        known = sum(1 for v in row.values() if norm_header(v) in FIELD_ALIASES)
        if known >= 2:
            return i
    return None


def read_csv(path: Path) -> Iterator[tuple[str, list[str], list[list[str]]]]:
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return
    grid = [{chr(65 + i): v.strip() for i, v in enumerate(r)} for r in rows[:5]]
    hi = _find_header(grid) or 0
    yield path.name, [c.strip() for c in rows[hi]], [r for r in rows[hi + 1:]]
