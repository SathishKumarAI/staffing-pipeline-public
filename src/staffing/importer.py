"""Read the staffing workbook with the standard library only.

An .xlsx is a zip of XML, and this needs eight columns off one sheet — that is a
zipfile and an ElementTree, not a pandas install. Keeps the tool's dependency
list to the web server and nothing else.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from .constants import DEFAULT_FIELD
from .tiers import suggest_tier

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_T = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"

# spreadsheet header -> our field name. Matched case-insensitively on a prefix,
# so "Data Confidence / Notes" and "Data Confidence" both land on `confidence`.
COLUMNS = {
    "company name": "name",
    "category": "category",
    "hq location": "hq",
    "website": "website",
    "linkedin": "linkedin",
    "founded": "founded",
    "data confidence": "confidence",
}


def _shared_strings(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(_T)) for si in root.findall("m:si", NS)]


def _sheet_rows(z: zipfile.ZipFile, shared: list[str], sheet_path: str) -> list[list[str]]:
    root = ET.fromstring(z.read(sheet_path))
    out = []
    for r in root.findall(".//m:sheetData/m:row", NS):
        vals = []
        for c in r.findall("m:c", NS):
            v = c.find("m:v", NS)
            if v is None:
                vals.append("")
            elif c.get("t") == "s":
                idx = int(v.text or 0)
                vals.append(shared[idx] if idx < len(shared) else "")
            else:
                vals.append(v.text or "")
        out.append(vals)
    return out


def _first_sheet_path(z: zipfile.ZipFile) -> str:
    names = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))
    if not names:
        raise ValueError("no worksheets in this file — is it really an .xlsx?")
    return names[0]


def read_companies(path: Path | str, field: str = DEFAULT_FIELD) -> list[dict]:
    """Parse the company sheet into rows ready for the database.

    The header is not row 1 — the sheet opens with a title and a "compiled on"
    line — so the header is found by looking for the row that contains
    "Company Name" rather than assumed to be at a fixed offset.
    """
    with zipfile.ZipFile(Path(path)) as z:
        shared = _shared_strings(z)
        raw = _sheet_rows(z, shared, _first_sheet_path(z))

    header_at = next(
        (i for i, r in enumerate(raw) if any("company name" in (c or "").lower() for c in r)),
        None,
    )
    if header_at is None:
        raise ValueError("no 'Company Name' header found in the first sheet")

    header = [(c or "").strip().lower() for c in raw[header_at]]
    index: dict[str, int] = {}
    for i, h in enumerate(header):
        for prefix, fieldname in COLUMNS.items():
            if h.startswith(prefix) and fieldname not in index:
                index[fieldname] = i

    if "name" not in index:
        raise ValueError("the header row has no company-name column")

    def cell(row: list[str], f: str) -> str:
        i = index.get(f)
        return row[i].strip() if i is not None and i < len(row) and row[i] else ""

    companies: list[dict] = []
    for r in raw[header_at + 1:]:
        name = cell(r, "name")
        if not name:
            continue
        conf = cell(r, "confidence")
        companies.append({
            "name": name,
            "category": cell(r, "category"),
            "hq": cell(r, "hq"),
            "website": cell(r, "website"),
            "linkedin": cell(r, "linkedin"),
            "founded": cell(r, "founded"),
            "confidence": conf,
            # the workbook's green/yellow split, as a fact you can filter on
            "verified": int(conf.lower().startswith("verified")),
            "tier": suggest_tier(name, cell(r, "category"), field),
        })
    return companies
