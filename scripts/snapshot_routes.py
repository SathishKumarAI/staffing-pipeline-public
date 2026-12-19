#!/usr/bin/env python
"""Dump every GET route's response, so a refactor can be diffed rather than trusted.

    python scripts/snapshot_routes.py --db copy.db > before.json
    # ... move the code ...
    python scripts/snapshot_routes.py --db copy.db > after.json
    diff before.json after.json        # must be empty

Markup and JSON that "look identical" after being moved often are not, and the
difference is content. Run it against a COPY of the real database: two-row
fixtures cannot tell you the 200-row pages still render the same.

Same-day only. `/api/queue` and `/api/review` are relative to today, so a
snapshot taken either side of midnight differs for a reason that is not the
refactor.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from staffing.api import WEB_DIR, create_app  # noqa: E402


def paths(client: TestClient) -> list[str]:
    """Every GET worth comparing, including ones that need an id from the data."""
    out = [
        "/api/stats",
        "/api/profile",
        "/api/contacts",
        "/api/companies",
        "/api/companies?tier=1",
        "/api/companies?tier=2&verified=true",
        "/api/companies?status=Not%20Started",
        "/api/companies?q=tek",
        "/api/companies?limit=5",
        "/api/queue",
        "/api/queue?tier=1",
        "/api/queue?tier=3",
        "/api/queue?n=3",
        "/api/review",
        "/api/review?days=30",
        "/api/tasks",
        "/api/tasks?open_only=false",
        "/api/today",
        "/api/today?ahead=14",
        "/api/today?quiet_days=1",
        "/api/interactions",
        "/api/export.csv",
        "/",
        "/bookmarklet",
        "/bookmarklet.js",
        "/bookmarklet-select.js",
        "/bookmarklet-firm.js",
        "/app.css",
        # The parts app.css imports. A snapshot that stops at app.css would
        # compare ten import lines and call any restyle "unchanged".
        *sorted(f"/css/{p.name}" for p in (WEB_DIR / "css").glob("*.css")),
        "/index.html",
        "/nope.js",                       # the 404 path through the static catch-all
    ]

    # Ids come from the data, so the snapshot covers real rows rather than 1..3.
    companies = client.get("/api/companies?limit=3").json()
    for c in companies:
        # Only unconfigured boards: a configured one would make this script hit
        # the network, and a snapshot must not depend on Greenhouse being up.
        if not c["board_type"]:
            out.append(f"/api/companies/{c['id']}/postings")

    tasks = client.get("/api/tasks").json()
    for t in tasks[:3]:
        if t["kind"] == "outreach":
            out += [f"/api/tasks/{t['id']}/draft?kind=connect",
                    f"/api/tasks/{t['id']}/draft?kind=message"]
        elif t["kind"] == "follow_up":
            out.append(f"/api/tasks/{t['id']}/draft?kind=follow_up")
        else:
            out.append(f"/api/tasks/{t['id']}/draft")      # a 400, and that shape matters too
    return out


def snapshot(db_path: str) -> dict:
    client = TestClient(create_app(db_path), raise_server_exceptions=False)
    out: dict[str, dict] = {}
    for p in paths(client):
        r = client.get(p)
        body = r.json() if "json" in r.headers.get("content-type", "") else r.text
        out[p] = {"status": r.status_code, "body": body}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", required=True, help="a COPY of the database to read")
    args = ap.parse_args(argv)
    if not Path(args.db).exists():
        print(f"no database at {args.db}", file=sys.stderr)
        return 2
    # Windows' console default is cp1252, and the drafts contain an arrow.
    sys.stdout.reconfigure(encoding="utf-8")
    json.dump(snapshot(args.db), sys.stdout, indent=1, sort_keys=True, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
