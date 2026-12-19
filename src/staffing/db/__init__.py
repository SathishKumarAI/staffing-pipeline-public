"""SQLite storage: the schema in `schema.py`, every query in `queries.py`.

Split when the single module passed 470 lines. Every name it exported is
re-exported here, so `from . import db` and `db.rows(...)` still mean what they
meant — no caller changed.

| Looking for | File |
|---|---|
| A table, a column, a migration, a backup, `connect()` | `schema.py` |
| A SELECT, an INSERT, anything about companies/tasks/contacts | `queries.py` |
"""

from __future__ import annotations

from .queries import (
    CHANNELS,
    DIRECTIONS,
    RESEARCH_TTL_HOURS,
    add_discovered_company,
    add_interaction,
    add_task,
    board,
    complete_task,
    exclude_category,
    excluded_categories,
    firm_marks,
    firm_posts,
    fresh_research,
    get_profile,
    get_resume,
    get_settings,
    gone_quiet,
    job_posts,
    link_post,
    one,
    open_tasks,
    profile_checklist,
    profile_gaps,
    queue_keep_warm,
    research_checked_at,
    research_items,
    restore_category,
    rows,
    save_job_post,
    save_profile,
    save_research,
    save_resume,
    save_settings,
    set_pin,
    submissions,
    timeline,
    upsert_company,
)
from .schema import (
    MIGRATIONS,
    PROFILE_FIELDS,
    SCHEMA,
    backup,
    connect,
    ensure_app_dir,
    migrate,
)

__all__ = [
    "CHANNELS", "DIRECTIONS", "MIGRATIONS", "PROFILE_FIELDS", "RESEARCH_TTL_HOURS",
    "SCHEMA", "add_discovered_company", "add_interaction", "add_task", "backup",
    "board", "complete_task", "connect", "ensure_app_dir", "exclude_category",
    "excluded_categories",
    "fresh_research", "get_profile", "gone_quiet", "migrate", "one", "open_tasks",
    "get_resume", "save_resume", "job_posts", "save_job_post", "profile_checklist",
    "submissions", "link_post", "firm_marks", "firm_posts", "get_settings", "save_settings",
    "queue_keep_warm",
    "profile_gaps", "research_checked_at", "research_items", "restore_category",
    "rows", "save_profile", "save_research", "set_pin", "timeline",
    "upsert_company",
]
