"""Build the static demo: every screen, sample data, no server.

Owns: making `site/` from `web/` plus the API's answers on the demo data
(`staffing.demo.build`) saved as JSON files, so Cloudflare (or any static host)
can serve the app for free. Does not own the sample data (`demo.py`) or
how the page reads the files (`web/static-demo.js`).

    python scripts/build_static_demo.py          # writes site/
    npx wrangler deploy             # wrangler.jsonc: a Worker serving site/

Only GET answers are saved. In the page, every other request is answered with a
403 that says this is a static copy; nothing is ever saved. A GET is looked up
by its path and query first, then by its path alone, so a search shows the
unfiltered list rather than nothing. The dates are those of the day it was
built: rebuild to move them.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from staffing import db, demo  # noqa: E402
from staffing.api import create_app  # noqa: E402
from staffing.constants import VIEWS  # noqa: E402

SITE = ROOT / "site"
DRAFT_KINDS = ("email", "connect", "message", "follow_up", "outreach")


def key(path: str, query: dict | None = None) -> str:
    """The file name for a request; `web/static-demo.js` computes the same."""
    q = urlencode(sorted((query or {}).items()))
    return re.sub(r"[^A-Za-z0-9_-]", "_", path + ("?" + q if q else "")) + ".json"


def urls(con) -> list[tuple[str, dict]]:
    """Every GET the screens make on the demo data, with the queries that matter."""
    plain = ["/api/companies", "/api/board", "/api/llm", "/api/queue", "/api/review",
             "/api/exclusions", "/api/tasks", "/api/contacts", "/api/drop-reasons",
             "/api/today", "/api/profile", "/api/resume/posts", "/api/stats", "/api/crm/stats",
             "/api/crm", "/api/insights", "/api/notices", "/api/roles/sources", "/api/roles",
             "/api/activity", "/api/offers", "/api/jobs", "/api/plan", "/api/library",
             "/api/settings", "/api/journal", "/api/status", "/api/practice",
             "/api/connections", "/api/strategy"]
    out = [(u, {}) for u in plain]
    ids = lambda sql: [r[0] for r in con.execute(sql)]  # noqa: E731
    for cid in ids("SELECT id FROM companies"):
        out += [(f"/api/companies/{cid}", {}), ("/api/interactions", {"company_id": cid})]
    for pid in ids("SELECT id FROM contacts"):
        out += [(f"/api/contacts/{pid}/points", {}), ("/api/interactions", {"contact_id": pid})]
    for tid in ids("SELECT id FROM tasks"):
        out += [(f"/api/tasks/{tid}/draft", {"kind": k}) for k in DRAFT_KINDS]
    out += [(f"/api/roles/{rid}", {}) for rid in ids("SELECT id FROM roles")]
    out += [(f"/api/journal/{d}", {}) for d in ids("SELECT day FROM journal")]
    # A visitor's own today is a later day than the build's: the page asks for
    # /api/journal/<their day>, and `static-demo.js` falls back to this one.
    out.append((f"/api/journal/{date.today().isoformat()}", {}))
    return out


def _save(file: Path, text: str) -> None:
    """Write one answer, with the builder's home folder shown as `~`."""
    home = str(Path.home())
    for form in (json.dumps(home)[1:-1], home):     # as JSON escapes it, and plain
        text = text.replace(form, "~")
    file.write_text(text, encoding="utf-8")


def build() -> int:
    os.environ["STAFFING_DEMO"] = "1"
    path = demo.build(Path(tempfile.mkdtemp()) / "demo.db")
    shutil.rmtree(SITE, ignore_errors=True)
    shutil.copytree(ROOT / "web", SITE)
    data = SITE / "_api"
    data.mkdir()
    con = db.connect(path)
    saved = 0
    with TestClient(create_app(path)) as client:
        for u, q in urls(con):
            r = client.get(u, params=q)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith(
                    "application/json"):
                _save(data / key(u, q), r.text)
                saved += 1
        today = data / key(f"/api/journal/{date.today().isoformat()}")
        if today.is_file():
            shutil.copy(today, data / key("/api/journal/_day"))
        for doc in client.get("/api/library").json().get("docs", []):
            q = {"path": doc["path"]}
            r = client.get("/api/library/read", params=q)
            if r.status_code == 200:
                _save(data / key("/api/library/read", q), r.text)
                saved += 1
    page = (SITE / "index.html").read_text(encoding="utf-8")
    tag = '<script type="module" src="/js/main.js"></script>'
    assert page.count(tag) == 1, "index.html no longer loads /js/main.js as expected"
    page = page.replace(tag, '<script src="/static-demo.js"></script>\n  ' + tag)
    (SITE / "index.html").write_text(page, encoding="utf-8")
    # Each screen is a literal route on the server. On Cloudflare the Worker in
    # wrangler.jsonc serves index.html for any path that is not a file
    # (single-page-application), which keeps /today in the address bar. A
    # _redirects rewrite came back as a 307 to / there, so none is written.
    return saved


if __name__ == "__main__":
    assert key("/api/interactions", {"company_id": 3}) == "_api_interactions_company_id_3.json"
    n = build()
    print(f"site/ written: {n} answers saved, {len(VIEWS)} screens")
