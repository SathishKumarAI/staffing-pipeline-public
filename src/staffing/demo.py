"""The public demo: sample data, the routes it turns off, and its hostnames.

Owns: building a fresh demo database (`build`), which requests a demo refuses
(`BLOCKED`, `blocked`), and which hostnames it answers on (`host_allowed`).
Does not own serving (`cli.cmd_demo`) or the guard that applies these
(`api.guard_cross_origin`).

The demo is a copy anybody on the internet can open, with no login. So:

- Its data is made up and rebuilt on every start, and the process exits after
  `DEMO_HOURS`, so Docker restarts it clean: whatever a visitor typed is gone
  within a day.
- It refuses every request that reads a file on the machine, sends a request
  out to the web, asks the local model, or takes an upload. A visitor gets a
  403 that says so, not a broken page.
- It answers only on the hostnames in `STAFFING_PUBLIC_HOSTS` (and loopback),
  so the DNS-rebinding guard still holds for every other name.

None of this is on unless `STAFFING_DEMO=1`. A normal start never builds demo
data and never answers a public hostname.
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path

DEMO_HOURS = 24

# (method, path pattern). Each one touches the machine or the outside world.
BLOCKED = [
    ("POST", r"/api/(import|backup)"),                       # a local file path; a copy on disk
    ("POST", r"/api/resume/read-file"),                      # reads any path you name
    ("POST", r"/api/resume/suggest"),                        # the local model
    ("POST", r"/api/companies/\d+/score"),                   # the local model
    ("POST", r"/api/companies/\d+/careers"),                 # fetches a firm's site
    ("GET", r"/api/companies/\d+/(postings|news)"),          # fetches boards and news
    ("GET", r"/api/contacts/\d+/signal"),                    # fetches news
    ("POST", r"/api/roles/(refresh/\d+|employers)"),         # reads job boards
    ("POST", r"/api/(capture|crm/promote|linkedin/archive)"),  # uploads and LinkedIn
    ("POST", r"/api/library/handbook"),                      # writes a file
    ("GET", r"/api/library/handbook"),                       # the owner's built handbook
]
_BLOCKED = [(m, re.compile(p + r"$")) for m, p in BLOCKED]


def on() -> bool:
    return os.environ.get("STAFFING_DEMO") == "1"


def blocked(method: str, path: str) -> bool:
    return any(m == method and rx.match(path) for m, rx in _BLOCKED)


def host_allowed(host: str) -> bool:
    """A hostname from STAFFING_PUBLIC_HOSTS: an exact name, or `*.suffix`."""
    for pat in (p.strip().lower() for p in os.environ.get("STAFFING_PUBLIC_HOSTS", "").split(",")):
        if pat and (host == pat or (pat.startswith("*.") and host.endswith(pat[1:]))):
            return True
    return False


# --- sample data ---------------------------------------------------------------
# Made-up people. Names are common first and last names put together; no real
# person is meant. Addresses use example.com, which is reserved for examples.
PEOPLE = [("Avery Brooks", "Technical Recruiter"), ("Jordan Patel", "Senior Recruiter"),
          ("Casey Nguyen", "Talent Acquisition Partner"), ("Riley Chen", "IT Recruiter"),
          ("Morgan Diaz", "Recruiting Manager"), ("Taylor Singh", "Technical Sourcer"),
          ("Quinn Murphy", "Staffing Specialist"), ("Drew Kim", "Recruiter")]
ROLES = [("Machine Learning Engineer", "Remote, US"), ("Data Scientist", "New York, NY"),
         ("AI Engineer, LLM Applications", "San Francisco, CA"),
         ("Applied Scientist II", "Seattle, WA"), ("ML Platform Engineer", "Austin, TX"),
         ("Data Engineer", "Chicago, IL")]
ROLE_TEXT = ("We are hiring a {title} to build and ship machine learning systems. You will "
             "work with Python, SQL, PyTorch, AWS and Docker, and with retrieval and large "
             "language models. Two years of experience or more.")


def build(path: Path | str) -> Path:
    """A fresh demo database at `path`, replacing any file there."""
    from . import cli, db
    from .contacts import capture

    path = Path(path)
    path.unlink(missing_ok=True)
    cli.starter_import(path)
    con = db.connect(path)
    today = date.today()
    firms = db.rows(con, "SELECT id, name FROM companies WHERE tier IN (1, 3) "
                         "ORDER BY name LIMIT 8")
    for (name, title), firm in zip(PEOPLE, firms, strict=False):
        slug = name.lower().replace(" ", "-")
        capture(con, {"name": name, "title": title, "company": firm["name"],
                      "profile_url": f"https://www.linkedin.com/in/demo-{slug}",
                      "source": "demo"})
        con.execute("UPDATE contacts SET email = ? WHERE name = ?",
                    (f"{slug.replace('-', '.')}@example.com", name))
    with con:
        for i, (title, place) in enumerate(ROLES):
            firm = firms[i % len(firms)]
            con.execute("UPDATE companies SET board_type = 'greenhouse', board_slug = ? "
                        "WHERE id = ?", (f"demo{firm['id']}", firm["id"]))
            seen = (today - timedelta(days=i % 3)).isoformat()
            con.execute("INSERT INTO roles (company_id, title, location, url, description, "
                        "posted, first_seen, last_seen, open) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)",
                        (firm["id"], title, place, f"https://example.com/jobs/{i + 1}",
                         ROLE_TEXT.format(title=title), seen, seen, today.isoformat()))
        f0 = firms[0]
        con.execute("INSERT INTO jobs (company_id, title, url, stage, notes, saved_at, "
                    "applied_at) VALUES (?, ?, ?, 'applied', 'Sample', ?, ?)",
                    (f0["id"], "Data Scientist", "https://example.com/jobs/2",
                     (today - timedelta(days=3)).isoformat(),
                     (today - timedelta(days=2)).isoformat()))
        con.execute("INSERT INTO journal (day, note, updated_at) VALUES (?, ?, ?)",
                    ((today - timedelta(days=1)).isoformat(),
                     "Wrote to two recruiters. Practised the STAR story about a model that "
                     "drifted.", datetime.now().isoformat(timespec="seconds")))
        con.execute("INSERT INTO practice (day, skill, question, answer, created_at) "
                    "VALUES (?, 'docker', 'Tell me about yourself.', ?, ?)",
                    ((today - timedelta(days=1)).isoformat(),
                     "I build machine learning systems end to end ...",
                     datetime.now().isoformat(timespec="seconds")))
        con.execute("INSERT INTO connections (name, how, company, met_on, next_on, learned, "
                    "created_at) VALUES ('Sam Rivera', 'alumni', 'Example Labs', ?, ?, ?, ?)",
                    ((today - timedelta(days=5)).isoformat(), today.isoformat(),
                     "Apply through the referral form; the team hires in spring.",
                     datetime.now().isoformat(timespec="seconds")))
    db.save_settings(con, {"asked": True})
    con.close()
    return path


if __name__ == "__main__":
    import tempfile

    os.environ["STAFFING_PUBLIC_HOSTS"] = "*.trycloudflare.com, demo.example.org"
    assert host_allowed("quick-fox.trycloudflare.com") and host_allowed("demo.example.org")
    assert not host_allowed("evil.example") and not host_allowed("trycloudflare.com.evil.example")
    assert blocked("POST", "/api/resume/read-file") and blocked("GET", "/api/companies/3/news")
    assert not blocked("GET", "/api/companies/3") and not blocked("POST", "/api/tasks/4/done")
    p = build(Path(tempfile.mkdtemp()) / "demo.db")
    from staffing import db
    c = db.connect(p)
    n = lambda t: db.one(c, f"SELECT COUNT(*) n FROM {t}")["n"]  # noqa: E731
    assert (n("companies"), n("contacts"), n("roles")) == (200, 8, 6), (n("contacts"), n("roles"))
    assert n("tasks") > 0 and n("jobs") == 1
    print("demo self-check ok")
