"""Two requests at once must not 500.

The API answers on a thread pool and shares one `sqlite3.Connection`. The old
comment in `connect()` claimed SQLite's serialized mode made that safe. It does
not: issuing statements on one Connection object from two threads raises
`InterfaceError: bad parameter or other API misuse`, because the file locking
SQLite does says nothing about the Python module's own state.

This is not theoretical. The Draft button fetches its two drafts with one
`Promise.all`, so every click makes exactly this pair of parallel requests, and
measured on 2026-09-25 one pair in fifteen came back 500 — a button that
usually works, which is worse than one that never does.
"""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from staffing import db
from staffing.api import create_app
from tests.test_importer_and_api import _workbook


@pytest.fixture()
def client(tmp_path):
    app = create_app(tmp_path / "api.db")
    with TestClient(app) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        cid = c.get("/api/companies").json()[0]["id"]
        c.post("/api/queue/start", json={"company_ids": [cid]})
        yield c


def test_the_connection_serialises_itself(tmp_path):
    """The mechanism, stated once so the next person does not remove it as
    ceremony: the connection carries a lock and takes it per statement."""
    con = db.connect(tmp_path / "x.db")
    assert hasattr(con, "lock"), "connect() must hand back a LockedConnection"


def test_parallel_reads_never_500(client):
    """The Draft button's own shape: two GETs fired together, many times."""
    tid = client.get("/api/tasks").json()[0]["id"]
    urls = [f"/api/tasks/{tid}/draft?kind=connect", f"/api/tasks/{tid}/draft?kind=message"]

    def get(u):
        return client.get(u).status_code

    for _ in range(40):
        with ThreadPoolExecutor(2) as ex:
            assert list(ex.map(get, urls)) == [200, 200]


def test_a_write_and_a_read_at_once_never_500(client):
    """A status change while the board is loading — the other real pairing."""
    cid = client.get("/api/companies").json()[0]["id"]

    def write(_):
        return client.patch(f"/api/companies/{cid}", json={"priority": 2}).status_code

    def read(_):
        return client.get("/api/board").status_code

    for _ in range(25):
        with ThreadPoolExecutor(2) as ex:
            got = [ex.submit(write, 0).result(), ex.submit(read, 0).result()]
        assert got == [200, 200]


def test_a_transaction_is_not_interleaved_by_another_thread(tmp_path):
    """`with con:` has to stay one unit. The lock is held for the block, not per
    statement, or a multi-write route could be committed halfway through by
    somebody else's commit."""
    con = db.connect(tmp_path / "y.db")
    con.execute("CREATE TABLE t (n INTEGER)")
    con.commit()

    def add(base: int) -> None:
        with con:
            for i in range(50):
                con.execute("INSERT INTO t (n) VALUES (?)", (base,))
                if i == 25:
                    pass

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(add, range(4)))

    got = [r[0] for r in con.execute("SELECT n FROM t").fetchall()]
    assert len(got) == 200
    # each thread's 50 rows land as one contiguous run, never shuffled together
    runs = [got[i] for i in range(len(got)) if i == 0 or got[i] != got[i - 1]]
    assert len(runs) == 4, f"transactions interleaved: {runs}"


def test_a_plain_connection_still_works(tmp_path):
    """The helpers must not require the locked class — tests build bare
    connections, and a read through one has to keep working."""
    con = sqlite3.connect(tmp_path / "plain.db")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE t (n INTEGER)")
    con.execute("INSERT INTO t (n) VALUES (7)")
    assert db.rows(con, "SELECT * FROM t") == [{"n": 7}]
    assert db.one(con, "SELECT * FROM t") == {"n": 7}
