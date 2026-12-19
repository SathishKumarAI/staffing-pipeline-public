"""Which docs the Docs screen shows, and the handbook: all of them in one file.

Owns: the list of docs and their reading order (`docs`), and writing the
handbook (`build`). Does not own turning Markdown into HTML (`mdhtml.py`) or
serving it (`routes/docs.py`).

The handbook is written to `HANDBOOK_PATH`, beside the database in
`~/.staffing-pipeline/`, never in the repo: the owner chose a local-only
central document that is never pushed (2026-12-18). It is rebuilt on request,
so it is as current as the docs were when the button was pressed, and it says
when that was.

Only `.md` files under the repo root are listed, and a request can open only a
path this list returned: a path is never joined from what the browser sent.
`docs/logs_dirs/` is personal pasted data and is never listed.
"""

from __future__ import annotations

import posixpath
import re
from datetime import datetime
from pathlib import Path

from .constants import APP_DIR, WEB_DIR
from .mdhtml import title

REPO_DIR = WEB_DIR.parent
HANDBOOK_PATH = APP_DIR / "handbook.md"

# Reading order: what it is, how to use it, where things are, why, what is left.
FIRST = ["README.md", "STATUS.md", "docs/FEATURES.md", "docs/MANUAL.md", "docs/DOCKER.md",
         "docs/LAYOUT.md", "docs/ARCHITECTURE.md", "docs/DECISIONS.md", "CLAUDE.md",
         "docs/BACKLOG.md", "docs/WORKLOG.md", "docs/OUTREACH.md", "docs/UI-GUIDE.md",
         "docs/COMPARISON.md", "docs/UI-AUDIT.md", "docs/NEXT.md", "docs/NEXT-SESSION.md",
         "docs/README.md"]
GROUPS = [("Start here", FIRST[:5]), ("How it is built", FIRST[5:9]),
          ("Work and history", FIRST[9:])]
NEVER = ("docs/logs_dirs/", ".venv", "Dice/", "node_modules/", ".pytest_cache/")
_MD_LINK = re.compile(r"\]\(([^)\s:]+\.md)(#[^)]*)?\)")


def _rebase(text: str, rel: str) -> str:
    """A doc's relative `.md` links, rewritten from the repo root. In one file
    `ARCHITECTURE.md` no longer says which folder it was written from."""
    def fix(m: re.Match) -> str:
        path = posixpath.normpath(posixpath.join(posixpath.dirname(rel), m.group(1)))
        return f"]({path}{m.group(2) or ''})"
    return _MD_LINK.sub(fix, text)


def _rel(p: Path) -> str:
    return p.relative_to(REPO_DIR).as_posix()


def docs() -> list[dict]:
    """Every doc that exists, grouped, in reading order. A missing one (the
    Docker image keeps docs/ out unless compose.yaml mounts it) is left out."""
    out: list[dict] = []

    from . import demo

    # The public demo shows the README and the folder maps, never the notes in
    # docs/ or STATUS.md: those are the owner's, wherever the demo is built.
    public = demo.on()

    def add(group: str, rel: str) -> None:
        p = REPO_DIR / rel
        if public and not (rel == "README.md" or rel.endswith("/README.md")
                           and rel.split("/")[0] in ("src", "web", "scripts", "tests")):
            return
        if p.is_file() and not rel.startswith(NEVER):
            out.append({"group": group, "path": rel, "bytes": p.stat().st_size,
                        "title": title(p.read_text(encoding="utf-8", errors="replace"), rel)})

    for group, paths in GROUPS:
        for rel in paths:
            add(group, rel)
    for group, pattern in (("Saved prompts", "docs/prompts/*.md"),
                           ("Sessions", "docs/sessions/*.md"),
                           ("Designs", "docs/specs/*.md")):
        for p in sorted(REPO_DIR.glob(pattern), reverse=group == "Sessions"):
            add(group, _rel(p))
    for top in ("src", "web", "scripts", "tests"):     # the code's folders, not .venv
        for p in sorted((REPO_DIR / top).glob("**/README.md")):
            add("Folder maps", _rel(p))
    return out


def read(path: str) -> str | None:
    """The text of one listed doc, or None when the path is not on the list."""
    listed = {d["path"] for d in docs()}
    if path not in listed:
        return None
    return (REPO_DIR / path).read_text(encoding="utf-8", errors="replace")


def build(out: Path | None = None) -> dict:
    """Every listed doc in one Markdown file, with a contents list first."""
    out = out or HANDBOOK_PATH          # read at call time, so a test can move it
    items = docs()
    stamp = f"{datetime.now():%Y-%m-%d %H:%M}"
    parts = [f"# Handbook: staffing-pipeline\n\nBuilt {stamp} from {len(items)} docs. "
             f"Kept on this machine only; rebuilt from the Docs screen.\n\n## Contents\n"]
    group = ""
    for d in items:
        if d["group"] != group:
            group = d["group"]
            parts.append(f"\n**{group}**\n")
        parts.append(f"- {d['title']} (`{d['path']}`)")
    for d in items:
        text = _rebase((REPO_DIR / d["path"]).read_text(encoding="utf-8", errors="replace"),
                       d["path"])
        # Each doc's headings move down one level, so the handbook keeps one H1.
        body = "\n".join("#" + line if line.startswith("#") else line
                         for line in text.splitlines())
        parts.append(f"\n\n---\n\n<!-- {d['path']} -->\n{body}")
    out.parent.mkdir(parents=True, exist_ok=True)
    data = "\n".join(parts) + "\n"
    out.write_text(data, encoding="utf-8")
    return {"path": str(out), "docs": len(items), "bytes": len(data.encode()), "built": stamp}


if __name__ == "__main__":
    listed = docs()
    paths = [d["path"] for d in listed]
    assert paths[0] == "README.md", paths[:3]
    assert not any(p.startswith("docs/logs_dirs/") for p in paths)
    assert read("../secrets.md") is None and read("docs/logs_dirs/x.md") is None
    assert read("README.md")
    got = _rebase("[a](ARCHITECTURE.md#x) [b](../README.md)", "docs/LAYOUT.md")
    assert got == "[a](docs/ARCHITECTURE.md#x) [b](README.md)", got
    print(f"handbook self-check ok: {len(listed)} docs")
