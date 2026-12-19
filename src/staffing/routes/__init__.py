"""HTTP routes, one module per group. Nothing here wires the app.

Each module exposes `router(con) -> APIRouter` — a factory, not a module-level
router, because the routes close over the one shared connection rather than
reaching for a global. `api.py` builds the app and mounts these.

Mount order is not cosmetic. `api.py` finishes with a `/{asset:path}` catch-all
for static files; added before these, it swallows every `/api/*` request.
"""

from __future__ import annotations

from . import (
    activity,
    companies,
    connections,
    contacts,
    crm,
    docs,
    insights,
    interactions,
    jobs,
    journal,
    linkedin,
    paste,
    plan,
    practice,
    profile,
    queue,
    research,
    roles,
    settings,
    status,
    strategy,
    submissions,
    tasks,
    workbook,
)

# The modules themselves, not their `router` functions. Re-exporting
# `from .queue import router as queue` would bind the name `queue` in this
# package to a function and shadow the submodule of the same name, so
# `import staffing.routes.queue` would hand you the function — which is exactly
# what a test that patches a name inside that module needs to reach.
__all__ = ["activity", "companies", "connections", "contacts", "crm", "docs", "insights",
           "interactions", "jobs", "journal", "linkedin", "paste", "plan", "practice",
           "profile", "queue", "research", "roles", "settings", "status", "strategy",
           "submissions", "tasks", "workbook"]
