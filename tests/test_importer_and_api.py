"""Reading the workbook, and the API contract the UI and bookmarklet depend on."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from staffing.api import create_app
from staffing.importer import read_companies
from staffing.postings import board_from_url

SHEET = """<?xml version="1.0"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
<row><c t="s"><v>0</v></c></row>
<row><c t="s"><v>1</v></c></row>
<row><c t="s"><v>2</v></c><c t="s"><v>3</v></c><c t="s"><v>4</v></c><c t="s"><v>5</v></c>
     <c t="s"><v>6</v></c><c t="s"><v>7</v></c><c t="s"><v>8</v></c><c t="s"><v>9</v></c></row>
<row><c t="s"><v>10</v></c><c t="s"><v>11</v></c><c t="s"><v>12</v></c><c t="s"><v>13</v></c>
     <c t="s"><v>14</v></c><c t="s"><v>15</v></c><c t="s"><v>16</v></c><c t="s"><v>17</v></c></row>
<row><c t="s"><v>18</v></c><c t="s"><v>19</v></c><c t="s"><v>20</v></c><c t="s"><v>21</v></c>
     <c t="s"><v>22</v></c><c t="s"><v>23</v></c><c t="s"><v>24</v></c><c t="s"><v>25</v></c>
</row></sheetData></worksheet>"""

STRINGS = ["US Staffing & Consulting Companies", "Compiled Aug 18, 2026.",
           "#", "Company Name", "Category", "HQ Location", "Website",
           "LinkedIn Company Page", "Founded", "Data Confidence / Notes",
           "1", "Motion Recruitment", "IT Staffing", "Boston, MA",
           "https://motionrecruitment.com/", "https://linkedin.com/company/motion", "1989",
           "Verified via search (name, website, HQ)",
           "2", "Tiny Regional Staffing", "Regional Multi-Specialty Staffing", "Akron, OH",
           "https://tiny.example/", "", "2011", "Aggregator-sourced; website not click-checked"]


def _workbook(tmp_path: Path) -> Path:
    si = "".join(f"<si><t>{s.replace('&', '&amp;')}</t></si>" for s in STRINGS)
    p = tmp_path / "wb.xlsx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", SHEET)
        z.writestr("xl/sharedStrings.xml",
                   f'<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/'
                   f'spreadsheetml/2006/main">{si}</sst>')
    return p


def test_header_is_found_below_the_title_rows(tmp_path):
    """The sheet opens with a title and a 'compiled on' line — a fixed offset
    would read the title as the header and import nothing."""
    rows = read_companies(_workbook(tmp_path), field="it")
    assert [r["name"] for r in rows] == ["Motion Recruitment", "Tiny Regional Staffing"]
    assert rows[0]["hq"] == "Boston, MA" and rows[0]["tier"] == 1
    assert rows[1]["tier"] == 3


def test_verified_flag_comes_from_the_confidence_note(tmp_path):
    rows = read_companies(_workbook(tmp_path), field="it")
    assert rows[0]["verified"] == 1        # "Verified via search…"
    assert rows[1]["verified"] == 0        # "Aggregator-sourced…"


def test_board_url_parsing():
    assert board_from_url("https://boards.greenhouse.io/acme/jobs/1") == ("greenhouse", "acme")
    assert board_from_url("https://jobs.lever.co/acme") == ("lever", "acme")
    assert board_from_url("https://jobs.ashbyhq.com/acme/") == ("ashby", "acme")
    assert board_from_url("https://acme.com/careers") == ("", "")


@pytest.fixture()
def client(tmp_path):
    app = create_app(tmp_path / "api.db")
    with TestClient(app) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        yield c


def test_import_then_queue_then_complete(client):
    companies = client.get("/api/companies").json()
    assert len(companies) == 2

    q = client.get("/api/queue").json()
    assert len(q["suggested"]) == 2 and not q["due"]

    ids = [c["id"] for c in q["suggested"]]
    started = client.post("/api/queue/start", json={"company_ids": ids}).json()
    assert started["tasks_created"] == 6            # research + apply + outreach each

    due = client.get("/api/queue").json()["due"]
    assert len(due) == 6
    outreach = next(t for t in due if t["kind"] == "outreach")
    nxt = client.post(f"/api/tasks/{outreach['id']}/done").json()
    assert nxt["kind"] == "follow_up"


def test_capture_accepts_text_plain_like_the_bookmarklet_sends(client):
    """The bookmarklet posts text/plain so the browser skips the CORS preflight —
    a JSON-only endpoint would 422 every real capture."""
    r = client.post("/api/capture", content='{"name":"Dana Lee","company":"Motion Recruitment",'
                                            '"profile_url":"https://linkedin.com/in/dana"}',
                    headers={"Content-Type": "text/plain"})
    assert r.status_code == 200
    assert r.json()["matched_company"] == "Motion Recruitment"
    assert client.get("/api/contacts").json()[0]["name"] == "Dana Lee"


def test_hand_set_tier_is_locked_against_reimport(client):
    def by_id(cid):
        # the list is ordered by priority/tier/name, so re-reading [0] after an
        # edit reads a different company — always look the row back up by id
        return next(c for c in client.get("/api/companies").json() if c["id"] == cid)

    cid = client.get("/api/companies").json()[0]["id"]
    client.patch(f"/api/companies/{cid}", json={"tier": 4})
    assert by_id(cid)["tier_locked"] == 1
    client.post("/api/retier", json={"field": "finance"})
    assert by_id(cid)["tier"] == 4


def test_export_csv_has_the_guides_seven_columns(client):
    ids = [c["id"] for c in client.get("/api/companies").json()]
    client.post("/api/queue/start", json={"company_ids": ids})
    text = client.get("/api/export.csv").text
    assert text.splitlines()[0] == ("Company,Category,Tier,Recruiter Name,Date Applied,"
                                    "Status,Next Follow-up")
    assert "Motion Recruitment" in text


def test_profile_round_trips_and_reports_gaps(client):
    """Section 7 of the guide: the answers recruiters ask for in the first two
    minutes, stored once so they cannot drift between firms."""
    empty = client.get("/api/profile").json()
    assert "an about-me blurb" in empty["gaps"] and "your rate" in empty["gaps"]

    saved = client.put("/api/profile", json={
        "blurb": "ML engineer, 6 years, shipped RAG search over 700k docs.",
        "role": "Senior ML Engineer", "availability": "two weeks",
        "location_pref": "Chicago or remote",
        "rate": "$80/hr", "salary": "$160k", "resume_path": "resume-it.pdf",
        "references_ready": True,
    }).json()
    assert saved["gaps"] == []
    assert client.get("/api/profile").json()["role"] == "Senior ML Engineer"

    # a partial update must not blank the fields it does not mention
    client.put("/api/profile", json={"rate": "$85/hr"})
    again = client.get("/api/profile").json()
    assert again["rate"] == "$85/hr" and again["role"] == "Senior ML Engineer"


def test_board_url_sets_the_company_board(client):
    cid = client.get("/api/companies").json()[0]["id"]
    r = client.post(f"/api/companies/{cid}/board",
                    json={"url": "https://jobs.lever.co/acmestaffing"})
    assert r.json() == {"board_type": "lever", "board_slug": "acmestaffing"}
    assert client.post(f"/api/companies/{cid}/board",
                       json={"url": "https://acme.com/careers"}).status_code == 400


def test_postings_are_silent_until_a_board_is_set(client):
    cid = client.get("/api/companies").json()[0]["id"]
    r = client.get(f"/api/companies/{cid}/postings").json()
    assert r["configured"] is False and r["jobs"] == []
