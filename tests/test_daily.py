"""The daily read: what one run does, what a dead board does, and when it runs next."""

import random
from datetime import date, datetime, timedelta

from staffing import daily, db, employers
from staffing.constants import DAILY_RETRY_MINUTES, DAILY_WINDOW
from staffing.routes import roles


def _jobs(*titles):
    return [{"title": t, "url": f"https://x.test/{t}", "location": "Remote", "posted": "",
             "description": ""} for t in titles]


def _seed(tmp_path, monkeypatch, boards):
    """Two firms with boards; no listed employers, so the run reads only these."""
    monkeypatch.setattr(roles, "EMPLOYERS", [])
    con = db.connect(tmp_path / "t.db")
    for name in boards:
        db.upsert_company(con, {"name": name, "category": "IT Staffing", "tier": 1})
        con.execute("UPDATE companies SET board_type = 'greenhouse', board_slug = ? "
                    "WHERE name = ?", (name.lower(), name))
    con.commit()
    return con


def test_a_dead_board_is_named_and_the_other_boards_are_still_read(tmp_path, monkeypatch):
    con = _seed(tmp_path, monkeypatch, ["Acme", "Dead"])

    def fetch(kind, slug, content=False):
        if slug == "dead":
            raise OSError("timed out")
        return _jobs("AI Engineer", "Sales Lead", "AI Intern")

    monkeypatch.setattr(roles, "fetch_postings", fetch)
    out = daily.run(con, "ai", "intern", say=lambda _: None)
    assert (out["boards"], out["failed"], out["kept"], out["new"]) == (2, ["Dead"], 1, 1)


def test_once_writes_one_activity_line_that_names_the_dead_board(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, ["Dead"]).close()
    monkeypatch.setattr(roles, "fetch_postings",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    daily.once(tmp_path / "t.db", "ai", "")
    con = db.connect(tmp_path / "t.db")
    rows = db.rows(con, "SELECT status, what FROM activity")
    assert len(rows) == 1 and rows[0]["status"] == 502 and "Dead" in rows[0]["what"]


def test_the_listed_employers_board_links_are_filled_in(tmp_path, monkeypatch):
    con = db.connect(tmp_path / "t.db")
    monkeypatch.setattr(roles, "fetch_postings", lambda *a, **k: [])
    out = daily.run(con, "ai", "", say=lambda _: None)
    assert out["employers_added"] == len(employers.EMPLOYERS) == out["boards"]


def _at(h, m=0):
    return datetime(2026, 12, 18, h, m)


def test_a_day_already_read_waits_for_tomorrows_window():
    """2026-12-16 ran at 08:19 and again at 15:28: today's window was picked twice."""
    rng = random.Random(1)
    start, end = DAILY_WINDOW
    for now in (_at(0, 5), _at(9), _at(23, 59)):
        for _ in range(200):
            at = daily.next_run(now, rng, done_today=True)
            assert at.date() == date(2026, 12, 19) and start <= at.hour < end


def test_a_missed_read_inside_the_window_is_made_up_within_the_hour():
    """2026-12-18: restarted at 16:15 after its 13:31 time, and waited for tomorrow."""
    rng = random.Random(2)
    for _ in range(200):
        at = daily.next_run(_at(16, 15), rng, done_today=False)
        assert _at(16, 15) < at <= _at(16, 15) + timedelta(minutes=DAILY_RETRY_MINUTES)


def test_an_unread_day_before_the_window_runs_inside_it_and_after_it_runs_tomorrow():
    rng = random.Random(3)
    start, end = DAILY_WINDOW
    for _ in range(200):
        early = daily.next_run(_at(3), rng, done_today=False)
        assert early.date() == date(2026, 12, 18) and start <= early.hour < end
        late = daily.next_run(_at(end, 30), rng, done_today=False)
        assert late.date() == date(2026, 12, 19) and start <= late.hour < end


def test_read_today_follows_the_roles_last_read_day(tmp_path, monkeypatch):
    con = _seed(tmp_path, monkeypatch, ["Acme"])
    assert not daily.read_today(tmp_path / "t.db")
    monkeypatch.setattr(roles, "fetch_postings", lambda *a, **k: [])
    daily.run(con, "ai", "", say=lambda _: None)        # a board that keeps nothing
    assert not daily.read_today(tmp_path / "t.db")
    monkeypatch.setattr(roles, "fetch_postings", lambda *a, **k: _jobs("AI Engineer"))
    daily.run(con, "ai", "", say=lambda _: None)
    assert daily.read_today(tmp_path / "t.db")


def test_a_first_start_loads_the_starter_firms_once_and_never_over_real_ones(tmp_path):
    from staffing import cli
    from staffing.constants import STARTER_WORKBOOK

    assert STARTER_WORKBOOK.is_file()
    dbfile = tmp_path / "t.db"
    assert cli.starter_import(dbfile) == 200
    assert cli.starter_import(dbfile) == 0                 # not a second time
    con = db.connect(dbfile)
    assert db.one(con, "SELECT COUNT(*) n FROM companies")["n"] == 200
    other = tmp_path / "mine.db"
    con = db.connect(other)
    db.upsert_company(con, {"name": "Acme", "category": "IT", "tier": 1})
    con.commit()
    assert cli.starter_import(other) == 0                  # a database with a firm is left alone
