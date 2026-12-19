"""Reading LinkedIn's own data download ("Get a copy of your data").

Owns: opening the zip LinkedIn sends, finding the files this app uses, and
turning their rows into plain dicts. Does not own writing them (the route,
`routes/linkedin.py`) or what counts as a recruiter (`crm.is_recruiter_title`).

| File in the zip | Becomes |
|---|---|
| `Connections.csv` | people: name, profile link, firm, title, the day you connected |
| `Company Follows.csv` | firms you follow, and the day |
| `Job Applications.csv` (in `Jobs/`) | jobs you applied to: firm, title, link, day |
| `Saved Jobs.csv` (in `Jobs/`) | jobs you saved |
| `Invitations.csv` | counted only |

Messages are not read: they hold other people's words, and this app keeps
what happened, not what was written (the activity-log rule). A file is found by
its name anywhere in the zip, and its header by the column it must have, so
LinkedIn's "Notes:" lines above a header are skipped. No network import: it
reads bytes you uploaded.

A zip is limited before it is read: an upload over `MAX_ZIP` or files that
expand past `MAX_UNPACKED` are refused, so a hostile zip cannot fill the disk.
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import datetime

MAX_ZIP = 100 * 1024 * 1024
MAX_UNPACKED = 300 * 1024 * 1024

# file key: (basename, a column its header must hold, header -> field)
FILES = {
    "connections": ("connections.csv", "first name", {
        "first name": "first", "last name": "last", "url": "profile_url",
        "email address": "email", "company": "company", "position": "title",
        "connected on": "connected_on"}),
    "follows": ("company follows.csv", "organization", {
        "organization": "name", "followed on": "followed_on"}),
    "applied": ("job applications.csv", "job title", {
        "application date": "date", "company name": "company", "job title": "title",
        "job url": "url"}),
    "saved": ("saved jobs.csv", "job title", {
        "saved date": "date", "company name": "company", "job title": "title",
        "job url": "url"}),
    "invitations": ("invitations.csv", "direction", {"direction": "direction"}),
}

DATE_FORMATS = ("%d %b %Y", "%m/%d/%y, %I:%M %p", "%m/%d/%y %I:%M %p", "%m/%d/%Y",
                "%Y-%m-%d", "%a %b %d %H:%M:%S UTC %Y", "%m/%d/%y")


def day(raw: str) -> str:
    """A LinkedIn date as YYYY-MM-DD, or '' when its shape is not one known here."""
    raw = (raw or "").strip()
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(raw, f).date().isoformat()
        except ValueError:
            continue
    return ""


def _rows(text: str, must: str, fields: dict[str, str]) -> list[dict]:
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines)
                  if must in [c.strip().lower() for c in next(csv.reader([ln]), [])]), None)
    if start is None:
        return []
    reader = csv.reader(lines[start:])
    header = [h.strip().lower() for h in next(reader)]
    out = []
    for r in reader:
        if not any(c.strip() for c in r):
            continue
        row = {fields[h]: (r[i].strip() if i < len(r) else "")
               for i, h in enumerate(header) if h in fields}
        out.append(row)
    return out


def read(data: bytes) -> dict[str, list[dict]]:
    """Every file this app uses from the zip, by key. ValueError for anything
    that is not a LinkedIn download within the limits."""
    if len(data) > MAX_ZIP:
        raise ValueError(f"that file is over {MAX_ZIP // 1024 // 1024} MB")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise ValueError("that is not a zip file; upload the .zip LinkedIn emailed you") from e
    with z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
            raise ValueError("that zip expands to more than a LinkedIn download does")
        by_name = {i.filename.rsplit("/", 1)[-1].lower(): i for i in z.infolist()}
        found: dict[str, list[dict]] = {}
        for key, (name, must, fields) in FILES.items():
            info = by_name.get(name)
            if info:
                text = z.read(info).decode("utf-8-sig", errors="replace")
                found[key] = _rows(text, must, fields)
    if not found:
        raise ValueError("no LinkedIn files in that zip (Connections.csv, Company Follows.csv, "
                         "Jobs/Job Applications.csv)")
    for c in found.get("connections", []):
        c["name"] = f"{c.pop('first', '')} {c.pop('last', '')}".strip()
        c["connected_on"] = day(c.get("connected_on", ""))
    for f in found.get("follows", []):
        f["followed_on"] = day(f.get("followed_on", ""))
    for k in ("applied", "saved"):
        for j in found.get(k, []):
            j["date"] = day(j.get("date", ""))
    return found


if __name__ == "__main__":
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Connections.csv", "Notes:\n\"When exporting...\"\n\nFirst Name,Last Name,URL,"
                   "Email Address,Company,Position,Connected On\nDana,Lee,"
                   "https://www.linkedin.com/in/dana-lee,,Acme Staffing,Technical Recruiter,"
                   "16 Dec 2025\n")
        z.writestr("Jobs/Job Applications.csv", "Application Date,Contact Email,Contact Phone "
                   "Number,Company Name,Job Title,Job Url,Resume Name,Question And Answers\n"
                   "\"12/1/25, 3:45 PM\",a@b.c,,Acme,ML Engineer,https://x.test/1,cv.pdf,\n")
    got = read(buf.getvalue())
    assert got["connections"][0] == {"profile_url": "https://www.linkedin.com/in/dana-lee",
                                      "email": "", "company": "Acme Staffing",
                                      "title": "Technical Recruiter",
                                      "connected_on": "2025-12-16", "name": "Dana Lee"}
    assert got["applied"][0]["date"] == "2025-12-01" and got["applied"][0]["company"] == "Acme"
    for bad in (b"not a zip", b""):
        try:
            read(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    print("linkedinarchive self-check ok")
