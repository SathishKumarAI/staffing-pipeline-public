"""LinkedIn's data download: a preview that writes nothing, an import that adds no task."""

import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from staffing import db
from staffing.api import create_app

CONN = ("Notes:\n\"When exporting your connection data...\"\n\n"
        "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
        "Dana,Lee,https://www.linkedin.com/in/dana-lee,DANA@ACME.COM,Acme Staffing,"
        "Technical Recruiter,16 Dec 2025\n"
        "Sam,Roe,https://www.linkedin.com/in/sam-roe,,Acme Staffing,ML Engineer,1 Jan 2026\n")
APPLIED = ("Application Date,Contact Email,Contact Phone Number,Company Name,Job Title,Job Url,"
           "Resume Name,Question And Answers\n"
           "\"12/1/25, 3:45 PM\",,,Acme Staffing,Data Scientist,https://x.test/1,cv.pdf,\n"
           "\"12/2/25, 9:00 AM\",,,Nowhere Inc,ML Engineer,https://x.test/2,cv.pdf,\n")
FOLLOWS = "Organization,Followed On\nAcme Staffing,Wed Mar 04 16:04:04 UTC 2026\n"


def _zip(**files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "t.db")) as c:
        c.con = db.connect(tmp_path / "t.db")
        db.upsert_company(c.con, {"name": "Acme Staffing", "category": "IT Staffing", "tier": 1})
        c.con.commit()
        yield c


def send(client, data, apply):
    return client.post(f"/api/linkedin/archive?apply={str(apply).lower()}", content=data,
                       headers={"Content-Type": "application/zip"})


ARCHIVE = _zip(**{"Connections.csv": CONN, "Jobs/Job Applications.csv": APPLIED,
                  "Company Follows.csv": FOLLOWS})


def test_a_preview_counts_what_it_would_add_and_writes_nothing(client):
    r = send(client, ARCHIVE, False).json()
    assert (r["connections"], r["recruiters_new"], r["applied_new"], r["applied_no_firm"],
            r["follows"]) == (2, 1, 1, 1, 1)
    assert db.one(client.con, "SELECT COUNT(*) n FROM contacts")["n"] == 0
    assert db.one(client.con, "SELECT COUNT(*) n FROM jobs")["n"] == 0


def test_an_import_adds_the_recruiter_job_and_follow_but_no_task_and_twice_adds_nothing(client):
    send(client, ARCHIVE, True)
    c = db.one(client.con, "SELECT name, email, company_id, source FROM contacts")
    assert (c["name"], c["email"], c["source"]) == ("Dana Lee", "dana@acme.com",
                                                    "linkedin download")
    assert c["company_id"] is not None
    j = db.one(client.con, "SELECT title, stage, applied_at FROM jobs")
    assert (j["title"], j["stage"], j["applied_at"]) == ("Data Scientist", "applied", "2025-12-01")
    assert db.one(client.con, "SELECT COUNT(*) n FROM tasks")["n"] == 0
    assert db.one(client.con, "SELECT at FROM firm_lists WHERE source = 'follows'")["at"] == \
        "2026-03-04"
    again = send(client, ARCHIVE, True).json()
    assert (again["recruiters_new"], again["applied_new"]) == (0, 0)
    assert db.one(client.con, "SELECT COUNT(*) n FROM contacts")["n"] == 1


def test_a_file_that_is_not_a_linkedin_download_is_a_400(client):
    assert send(client, b"not a zip", False).status_code == 400
    assert send(client, _zip(**{"notes.txt": "hello"}), False).status_code == 400
