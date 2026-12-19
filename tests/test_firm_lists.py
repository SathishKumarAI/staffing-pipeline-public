"""Outside lists of firms: what is read, what is refused, and that a mark never edits a firm."""

import zipfile

import pytest
from fastapi.testclient import TestClient

from staffing import cli, db, firmlists
from staffing.api import create_app

M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _xlsx(path, sheets):
    """A minimal workbook: {sheet name: rows}, every cell a shared string."""
    strings: list[str] = []

    def ref(s):
        if s not in strings:
            strings.append(s)
        return strings.index(s)

    with zipfile.ZipFile(path, "w") as z:
        books, rels = [], []
        for i, (name, rows) in enumerate(sheets.items(), 1):
            xml = "".join(
                "<row>" + "".join(f'<c t="s"><v>{ref(v)}</v></c>' for v in r) + "</row>"
                for r in rows)
            z.writestr(f"xl/worksheets/sheet{i}.xml",
                       f'<worksheet xmlns="{M}"><sheetData>{xml}</sheetData></worksheet>')
            books.append(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>')
            rels.append(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>')
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{M}" xmlns:r="{R}"><sheets>'
                                      f'{"".join(books)}</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                   f'relationships">{"".join(rels)}</Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{M}">' + "".join(
            f"<si><t>{s.replace('&', '&amp;')}</t></si>" for s in strings) + "</sst>")
    return path


@pytest.fixture
def files(tmp_path):
    follows = _xlsx(tmp_path / "Company Follows.xlsx", {"Company Follows": [
        ["Organization", "Followed On"],
        ["Acme Staffing, Inc.", "Wed Mar 04 16:04:04 UTC 2026"],
        ["Someone Else", "Wed Mar 04 16:01:36 UTC 2026"]]})
    majors = _xlsx(tmp_path / "comp list in USA.xlsx", {
        "companies by major": [["Computer Science", "Acme Staffing"],
                               ["Statistics", "Acme Staffing"]],
        "OPT by Major - after Grad": [["Primary_Major", "Employer_Name"],
                                      ["Computer Science", "ACME STAFFING LLC"]]})
    return follows, majors


def test_each_list_is_read_by_its_shape_and_a_follow_date_becomes_a_day(files):
    follows, majors = files
    got = firmlists.read(follows)
    assert got["follows"][0] == {"name": "Acme Staffing, Inc.", "major": "",
                                 "at": "2026-03-04"}
    got = firmlists.read(majors)
    assert len(got["by_major"]) == 2 and got["opt"][0]["major"] == "Computer Science"


def test_a_file_that_is_none_of_the_lists_is_refused(tmp_path):
    other = _xlsx(tmp_path / "Connections.xlsx", {"Connections": [
        ["First Name", "Last Name", "URL"], ["Dana", "Lee", "https://x"]]})
    with pytest.raises(ValueError, match="not LinkedIn's Company Follows"):
        firmlists.read(other)


def test_reading_twice_replaces_the_rows_and_the_firm_shows_its_marks_unchanged(
        tmp_path, files):
    dbfile = tmp_path / "t.db"
    con = db.connect(dbfile)
    db.upsert_company(con, {"name": "Acme Staffing", "category": "IT Staffing", "tier": 1})
    con.commit()
    before = dict(db.one(con, "SELECT * FROM companies"))
    for _ in range(2):
        assert cli.main(["--db", str(dbfile), "lists", *map(str, files)]) == 0
    con = db.connect(dbfile)
    assert db.one(con, "SELECT COUNT(*) n FROM firm_lists")["n"] == 2 + 2 + 1
    assert dict(db.one(con, "SELECT * FROM companies")) == before      # a mark, not an edit
    with TestClient(create_app(dbfile)) as c:
        marks = c.get(f"/api/companies/{before['id']}").json()["lists"]
    assert marks == {"follows": "2026-03-04", "opt": ["Computer Science"], "majors": 2}
