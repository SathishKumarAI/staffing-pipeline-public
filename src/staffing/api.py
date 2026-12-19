"""Builds the app: the security boundary, the error shape, the static files.

Binds 127.0.0.1 — never expose this. There is no auth, because there is no
network surface: the server answers only on loopback and the data is your own job
search. The one exception it must make is the bookmarklet, which posts from a
linkedin.com page — so CORS names that origin and no other. Allowing "*" here
would let any website you visit read your pipeline.

Routes live in `routes/`, one module per group; this file owns only what is true
of the whole app. If you are looking for a query, it is not here.
"""

from __future__ import annotations

import os
import time
import traceback
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
)
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import activity, db, demo, routes
from .constants import DB_PATH, VIEWS, WEB_DIR

LINKEDIN_ORIGINS = ["https://www.linkedin.com", "https://linkedin.com"]
CAPTURE_PATH = "/api/capture"   # the only route a linkedin.com page may reach


# `testserver` is the name Starlette's TestClient sends. It is not a name a
# public DNS can serve, so allowing it opens nothing.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "testserver"})


def create_app(db_path: Path | str = DB_PATH) -> FastAPI:
    app = FastAPI(title="staffing-pipeline", docs_url="/api/docs")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=LINKEDIN_ORIGINS,     # the bookmarklet only; not "*"
        allow_methods=["POST", "GET"],
        allow_headers=["Content-Type"],
    )
    @app.middleware("http")
    async def guard_cross_origin(request: Request, call_next):
        """Everything a linkedin.com page is allowed to do, which is one route.

        CORS is per-app, not per-route, so naming linkedin.com as an allowed
        origin handed that origin the whole API — any script running on a page
        you have open there could read your pipeline or start a week of work in
        it. The bookmarklet needs exactly `/api/capture`, so that is all any
        cross-origin caller gets.

        The header on the way out is Chrome's Private Network Access check: it
        asks a public https page's request to a loopback server for it before it
        will deliver the response. Without it the bookmarklet fails silently.
        """
        # Two more doors, both found in review on 2026-12-12, both closed here.
        #
        # DNS rebinding: a page on evil.example can re-point its own name at
        # 127.0.0.1, and the browser then treats this API as that page's own
        # origin. The request still says `Host: evil.example`, so a Host that
        # is not loopback is refused. With no auth, this is the only thing
        # between any web page and `/api/resume/read-file`.
        #
        # A plain cross-site POST needs no CORS permission to be SENT, only to
        # be read: any page could have added firms or ticked tasks done. So an
        # Origin that is neither this app nor LinkedIn-reaching-capture is
        # refused outright, not merely denied the answer.
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
        # The public demo (`demo.py`, STAFFING_DEMO=1 only) also answers on the
        # names it is given, and refuses every route that reaches past its own data.
        public = demo.on()
        if host not in LOOPBACK_HOSTS and not (public and demo.host_allowed(host)):
            return JSONResponse({"detail": "this server answers on loopback only"},
                                status_code=403)
        if public and demo.blocked(request.method, request.url.path):
            return JSONResponse({"detail": "the public demo does not do this; run your own "
                                 "copy to use it"}, status_code=403)
        origin = request.headers.get("origin")
        if origin is not None:
            origin_host = (urlsplit(origin).hostname or "").lower()
            own = origin_host in LOOPBACK_HOSTS or (public and demo.host_allowed(origin_host))
            capture = origin in LINKEDIN_ORIGINS and request.url.path == CAPTURE_PATH
            if not own and not capture:
                return JSONResponse(
                    {"detail": f"cross-origin requests may only reach {CAPTURE_PATH}"},
                    status_code=403,
                )
        response = await call_next(request)
        if request.headers.get("origin") in LINKEDIN_ORIGINS:
            response.headers["Access-Control-Allow-Private-Network"] = "true"
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        """A bug must reach the UI as a sentence, not as a dead fetch.

        The UI reads `detail` off a failed response; an unhandled exception used
        to close the connection with nothing in that shape, so the page showed a
        silent no-op and the traceback lived only in the terminal. It still goes
        to the terminal — that is where you debug it — but the browser now says
        what broke.
        """
        traceback.print_exc()
        return JSONResponse({"detail": f"{type(exc).__name__}: {exc}"}, status_code=500)

    @app.exception_handler(StarletteHTTPException)
    async def refused(request: Request, exc: StarletteHTTPException):
        """Unchanged for the caller. It only leaves the reason where the
        activity log can read it: a response body is a stream by the time a
        middleware sees it."""
        request.state.detail = str(exc.detail)
        return await http_exception_handler(request, exc)

    con = db.connect(db_path)
    activity.prune(con)
    activity_file = activity.file_logger(db_path)

    @app.middleware("http")
    async def keep_activity(request: Request, call_next):
        """One entry per request that changed something, failed, or was refused.

        Registered after `guard_cross_origin`, so it wraps it: a request turned
        away at the door is logged too, and that is the entry worth having.
        What an entry holds, and never holds, is in `activity.py`.
        """
        began = time.perf_counter()
        path = request.url.path

        def keep(status: int, detail: str = "") -> None:
            reading = request.method in ("GET", "HEAD", "OPTIONS") and status < 400
            # The log's own screen, and a missing asset, would fill the log.
            if reading or path == "/api/activity" or not path.startswith("/api/"):
                return
            endpoint = request.scope.get("endpoint")
            activity.record(
                con, activity_file, method=request.method, path=path, status=status,
                ms=int((time.perf_counter() - began) * 1000),
                endpoint=getattr(endpoint, "__name__", ""),
                detail=detail or getattr(request.state, "detail", ""))

        try:
            response = await call_next(request)
        except Exception as exc:
            keep(500, f"{type(exc).__name__}: {exc}")
            raise
        keep(response.status_code,
             "turned away at the door" if request.scope.get("endpoint") is None
             and response.status_code == 403 else "")
        return response

    for mod in (routes.companies, routes.queue, routes.tasks, routes.contacts,
                routes.interactions, routes.research, routes.profile,
                routes.crm, routes.paste, routes.insights,
                routes.roles, routes.activity, routes.submissions, routes.jobs, routes.plan,
                routes.docs, routes.settings, routes.journal, routes.status,
                routes.practice, routes.connections, routes.strategy,
                routes.linkedin):
        app.include_router(mod.router(con))
    app.include_router(routes.workbook.router(con, db_path))   # also needs the file path

    # ------------------------------------------------------------------- the UI
    # Everything below is a catch-all or nearly one, so it is mounted last on
    # purpose: `/{asset:path}` matches `/api/anything` too, and mounting it
    # before the routers above would swallow the entire API.
    @app.get("/bookmarklet", response_class=HTMLResponse)
    def bookmarklet_page() -> str:
        return (WEB_DIR / "bookmarklet.html").read_text(encoding="utf-8")

    @app.get("/bookmarklet.js", response_class=PlainTextResponse)
    def bookmarklet_js() -> str:
        return (WEB_DIR / "bookmarklet.js").read_text(encoding="utf-8")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return (WEB_DIR / "index.html").read_text(encoding="utf-8")

    # One route per screen, so /board can be reloaded, bookmarked and pasted.
    #
    # One literal path per screen in VIEWS rather than one `/{view}` parameter: a single-segment
    # parameter also matches `/app.css`, and because a handler that raises 404
    # ends the request rather than falling through to the asset route, the
    # stylesheet would simply stop loading. Literal paths match only themselves,
    # and anything else still reaches the asset handler and 404s honestly.
    for _view in VIEWS:
        app.add_api_route(f"/{_view}", index, methods=["GET"], response_class=HTMLResponse,
                          include_in_schema=False)

    @app.get("/{asset:path}")
    def static_asset(asset: str) -> FileResponse:
        p = (WEB_DIR / asset).resolve()
        if not p.is_file() or WEB_DIR.resolve() not in p.parents:
            raise HTTPException(404, "not found")
        # no-cache, not no-store: the browser may keep the file but must revalidate.
        # Without it an edited app.css keeps rendering the old layout until a hard
        # reload, which reads as "the change did not work".
        return FileResponse(p, headers={"Cache-Control": "no-cache"})

    return app


def app_from_env() -> FastAPI:
    """The same app, for `staffing dev`.

    `uvicorn --reload` re-imports the app in a child process, so it needs an
    import string rather than an object — which leaves no way to pass the
    database path as an argument. The env var is that way. `serve` does not use
    this; it builds the app directly and hands uvicorn the object.
    """
    return create_app(os.environ.get("STAFFING_DB") or DB_PATH)
