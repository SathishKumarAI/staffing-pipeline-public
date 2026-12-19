"""Command line: get companies in, serve the UI, read the boards. Seven verbs, no framework.

    python -m staffing import ~/Downloads/US_Staffing_JobSearch_Workbook.xlsx --field it
    python -m staffing serai ~/serai/active_companies.json
    python -m staffing lists "Company Follows.xlsx" "comp list in USA.xlsx"
    python -m staffing serve
    python -m staffing dev        # the same, restarting when you save a file
    python -m staffing daily      # read every job board now, once
    python -m staffing schedule   # the same, once a day at a random time (see daily.py)
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import db
from .constants import DB_PATH, DEFAULT_FIELD, FIELDS, STARTER_WORKBOOK, TIER_LABEL
from .importer import read_companies
from .tiers import suggest_tier, tier_counts


def cmd_import(args: argparse.Namespace) -> int:
    # Read the workbook before touching the database: a malformed file should
    # fail having changed nothing.
    rows = read_companies(args.workbook, args.field)
    saved = db.backup(args.db)
    con = db.connect(args.db)
    with con:                       # all 200 rows land, or none of them do
        for c in rows:
            db.upsert_company(con, c)
    if saved:
        print(f"backed up to {saved}")
    all_c = db.rows(con, "SELECT * FROM companies")
    print(f"imported {len(rows)} rows from {Path(args.workbook).name} -> {args.db}")
    print(f"{len(all_c)} companies, {sum(c['verified'] for c in all_c)} verified")
    for tier, n in sorted(tier_counts(all_c).items()):
        print(f"  tier {tier}  {TIER_LABEL[tier]:<32} {n}")
    return 0


def cmd_serai(args: argparse.Namespace) -> int:
    """Read serai's local output in as companies. A bridge, not a merge.

    Reads the file before touching the database, and writes in one transaction:
    a half-imported discovery run that reports success is worse than none.
    """
    from . import serai

    rows = serai.read_companies(args.file)      # raises on a file that is not serai's
    saved = db.backup(args.db)
    con = db.connect(args.db)
    tally: dict[str, int] = {}
    with con:
        for c in rows:
            what = db.add_discovered_company(con, c, suggest_tier(c["name"], "", args.field))
            tally[what] = tally.get(what, 0) + 1
    if saved:
        print(f"backed up to {saved}")
    print(f"read {len(rows)} companies from {Path(args.file).name}")
    for what, n in sorted(tally.items()):
        print(f"  {what:<16} {n}")
    no_board = [c["name"] for c in rows if not c["board_type"]]
    if no_board:
        # Named rather than counted: "12 firms have no board" is a number you
        # cannot act on, and these are the ones whose Open roles column stays
        # empty for a reason that is not "they are not hiring".
        print(f"  no fetchable board: {', '.join(no_board[:8])}"
              f"{f' and {len(no_board) - 8} more' if len(no_board) > 8 else ''}")
    print("Everything arrived unverified and unstarted — nothing entered your week.")
    return 0


def cmd_lists(args: argparse.Namespace) -> int:
    """Read outside lists of firms (LinkedIn's Company Follows, employers by
    major) into `firm_lists`. Every file is read before anything is written,
    and each source found replaces that source's rows in one transaction."""
    from . import firmlists

    found: dict[str, list[dict]] = {}
    for f in args.files:
        found.update(firmlists.read(f))          # raises on a file it does not know
    saved = db.backup(args.db)
    con = db.connect(args.db)
    with con:
        for source, rows in found.items():
            con.execute("DELETE FROM firm_lists WHERE source = ?", (source,))
            con.executemany(
                "INSERT INTO firm_lists (source, name, name_key, major, at) VALUES (?, ?, ?, ?, ?)",
                [(source, r["name"], firmlists.name_key(r["name"]), r["major"], r["at"])
                 for r in rows])
    if saved:
        print(f"backed up to {saved}")
    mine = {firmlists.name_key(r["name"]) for r in db.rows(con, "SELECT name FROM companies")}
    for source, rows in sorted(found.items()):
        keys = {firmlists.name_key(r["name"]) for r in rows}
        print(f"  {source:<9} {len(rows):>6} rows, {len(keys):>5} firms, "
              f"{len(keys & mine):>3} of yours")
    return 0


def starter_import(db_path: Path | str) -> int:
    """Load the starter workbook into a database with no firms. Answers how many
    were loaded: 0 when there are firms already, or no workbook beside the app.

    A database with even one firm is never touched: this is a first start, not
    a re-import, so nobody's triage can be refreshed by a restart."""
    con = db.connect(db_path)
    if db.one(con, "SELECT COUNT(*) n FROM companies")["n"] or not STARTER_WORKBOOK.is_file():
        return 0
    rows = read_companies(STARTER_WORKBOOK, DEFAULT_FIELD)
    with con:
        for c in rows:
            db.upsert_company(con, c)
    return len(rows)


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from . import demo
    from .api import create_app

    if demo.on():
        import threading

        demo.build(args.db)
        print(f"demo: sample data built; exits in {demo.DEMO_HOURS} h so a restart resets it")
        threading.Timer(demo.DEMO_HOURS * 3600, os._exit, (0,)).start()
    elif n := starter_import(args.db):
        print(f"first start: loaded {n} firms from {STARTER_WORKBOOK.name}")

    print(f"UI      http://127.0.0.1:{args.port}/")
    print(f"Bookmarklet setup  http://127.0.0.1:{args.port}/bookmarklet")
    uvicorn.run(create_app(args.db), host=args.host, port=args.port, log_level="warning")
    return 0


def cmd_daily(args: argparse.Namespace) -> int:
    """The daily read, once, now. `schedule` runs the same thing every day."""
    from . import daily

    out = daily.once(args.db, args.terms, args.skip)
    print(f"read {out['boards'] - len(out['failed'])} of {out['boards']} boards: "
          f"{out['kept']} roles kept, {out['new']} new; "
          f"{out['employers_added']} employers added; {out['keep_warm']} keep-in-touch tasks")
    if out["failed"]:
        print(f"did not answer: {', '.join(out['failed'])}")
    return 0


def cmd_schedule(args: argparse.Namespace) -> int:
    """Run the daily read at a random time each day, until stopped."""
    from . import daily

    daily.forever(args.db, args.terms, args.skip)
    return 0


def _dev_worker(db: str, port: int) -> None:
    """One `serve`, with no reloader of its own.

    Module level, and plain strings and ints for arguments, because watchfiles
    starts this in a child process with **spawn** — the target and its arguments
    are pickled to get there.
    """
    import os

    import uvicorn

    os.environ["STAFFING_DB"] = db
    uvicorn.run("staffing.api:app_from_env", factory=True,
                host="127.0.0.1", port=port, log_level="warning")


def cmd_dev(args: argparse.Namespace) -> int:
    """`serve`, but restarting whenever a source file is saved.

    Kept separate rather than a `--reload` flag on `serve`: the reloader watches
    the filesystem and restarts the process mid-write, which is not something to
    have pointed at the database you actually work out of by accident.

    **Not uvicorn's own `--reload`, deliberately.** On Windows uvicorn restarts
    its worker with `os.kill(pid, CTRL_C_EVENT)`, and that event ignores the pid
    it is handed: Windows delivers it to the *caller's console process group*.
    Started with no console attached — a background launch, redirected stdio,
    anything a script or an agent runs — the worker never receives it,
    `process.join()` then waits for a process nobody asked to stop, and the
    original worker keeps answering. The symptom is one `detected changes …
    Reloading...` line and a server that serves the old code for ever (COD-219).
    Measured on this box: worker pid identical before and after the save.

    watchfiles ships with `uvicorn[standard]` and is what uvicorn watches files
    with anyway. Its `run_process` stops the child with `terminate()`, which
    needs no console, so this works the same in a terminal and out of one. The
    `__main__` guard in `__main__.py` is load-bearing here: spawn re-imports it
    in the child.
    """
    from watchfiles import run_process

    print(f"UI      http://127.0.0.1:{args.port}/   (reloading on save)")
    run_process(Path(__file__).resolve().parent, target=_dev_worker,
                args=(str(args.db), args.port))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="staffing", description=__doc__)
    p.add_argument("--db", default=str(DB_PATH), help=f"database file (default {DB_PATH})")
    sub = p.add_subparsers(dest="cmd", required=True)

    imp = sub.add_parser("import", help="load the staffing workbook")
    imp.add_argument("workbook")
    imp.add_argument("--field", default=DEFAULT_FIELD, choices=sorted(FIELDS),
                     help="your field — decides which firms are tier 1")
    imp.set_defaults(func=cmd_import)

    ser = sub.add_parser("serai", help="read serai's active_companies.json / "
                                       "discovered_companies.json in as companies")
    ser.add_argument("file")
    ser.add_argument("--field", default=DEFAULT_FIELD, choices=sorted(FIELDS),
                     help="your field — decides which of the discovered firms are tier 1")
    ser.set_defaults(func=cmd_serai)

    lst = sub.add_parser("lists", help="read LinkedIn's Company Follows export or the "
                                       "employers-by-major workbook, as marks on firms")
    lst.add_argument("files", nargs="+")
    lst.set_defaults(func=cmd_lists)

    srv = sub.add_parser("serve", help="run the local UI + API")
    srv.add_argument("--port", type=int, default=8010)
    # Loopback by default, and it must stay the default: the API has no auth.
    # Only the container passes 0.0.0.0, and compose.yaml publishes it on the
    # host's 127.0.0.1 alone.
    srv.add_argument("--host", default="127.0.0.1", help=argparse.SUPPRESS)
    srv.set_defaults(func=cmd_serve)

    for verb, func, text in (
            ("daily", cmd_daily, "read every job board now, once"),
            ("schedule", cmd_schedule, "read every job board once a day, at a random time")):
        run = sub.add_parser(verb, help=text)
        # Empty means "use your settings", which is what the Roles screen uses.
        run.add_argument("--terms", default=os.environ.get("STAFFING_ROLE_TERMS", ""),
                         help="words a role's title must hold, comma separated")
        run.add_argument("--skip", default=os.environ.get("STAFFING_ROLE_SKIP", ""),
                         help="words that drop a role, comma separated")
        run.set_defaults(func=func)

    dev = sub.add_parser("dev", help="run it with reload-on-save, for working on the code")
    dev.add_argument("--port", type=int, default=8010)
    dev.set_defaults(func=cmd_dev)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
