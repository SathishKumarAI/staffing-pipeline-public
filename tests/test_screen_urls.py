"""Each screen has a URL, and the three places that name the screens agree.

`/board` has to survive a reload, a bookmark and a paste. That means the server
answers seven paths with index.html — and the names now live in three files:
`constants.VIEWS`, the nav buttons in `index.html`, and `DRAW` in
`web/js/main.js`. Three copies of one list drift, and the drift is silent: a
screen missing from VIEWS 404s on reload while working perfectly from the nav.

Named for the failure each catches.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from staffing.api import WEB_DIR, create_app
from staffing.constants import VIEWS


@pytest.fixture()
def client(tmp_path):
    with TestClient(create_app(tmp_path / "api.db")) as c:
        yield c


def _read(name: str) -> str:
    return (WEB_DIR / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("view", VIEWS)
def test_every_screen_answers_on_its_own_url(client, view):
    r = client.get(f"/{view}")
    assert r.status_code == 200
    assert "<title>Staffing pipeline</title>" in r.text


def test_the_nav_and_the_server_name_the_same_screens():
    """A nav button with no server path works until you reload on it."""
    in_html = re.findall(r'data-view="([a-z]+)"', _read("index.html"))
    assert in_html == VIEWS


def test_the_draw_table_and_the_server_name_the_same_screens():
    """A screen in VIEWS with no entry in DRAW throws on arrival instead of
    rendering — `DRAW[view]()` is not a function."""
    body = _read("js/main.js").split("const DRAW = {", 1)[1].split("};", 1)[0]
    assert re.findall(r"^\s*([a-z]+):", body, re.M) == VIEWS


def test_every_screen_has_a_section_to_render_into():
    html = _read("index.html")
    for view in VIEWS:
        assert f'id="view-{view}"' in html, view


def test_a_mistyped_asset_still_404s_rather_than_returning_the_page(client):
    """The reason the seven paths are literal instead of one `/{view}`.

    A catch-all that serves index.html for anything unmatched answers 200 with
    HTML for `/js/typo.js`, the browser fails to parse it as JavaScript, and
    `web/js` has no build step that would have caught the rename. A 404 is the
    only signal there is."""
    assert client.get("/js/typo.js").status_code == 404
    assert client.get("/nosuchscreen").status_code == 404


def test_the_stylesheet_still_loads(client):
    """The bug this nearly shipped with: `/{view}` as a single-segment path
    parameter also matches `/app.css`, and a handler that raises 404 ends the
    request rather than falling through to the asset route."""
    r = client.get("/app.css")
    assert r.status_code == 200
    assert r.headers["Cache-Control"] == "no-cache"


def test_the_api_is_not_shadowed_by_a_screen_path(client):
    """`/api/...` must keep reaching the API however the screen routes are
    registered."""
    assert client.get("/api/stats").status_code == 200


def test_screen_names_are_not_files_in_web(client):
    """A screen called `app.css` would make one of these two rules unreachable.
    Nothing in VIEWS may collide with something served out of web/."""
    for view in VIEWS:
        assert not (Path(WEB_DIR) / view).exists(), view


def test_the_palette_is_served_and_its_two_searches_take_q_and_limit(client):
    """Ctrl+K owns no search of its own: it calls the two list routes with `q`
    and `limit`. Rename either parameter and the palette lists every firm for
    every query, with nothing saying so."""
    assert client.get("/js/palette.js").status_code == 200
    assert 'id="palette"' in _read("index.html")
    for route in ("/api/companies", "/api/contacts"):
        r = client.get(route, params={"q": "no-such-name-anywhere", "limit": 6})
        assert r.status_code == 200
        assert r.json() == []


def test_every_part_the_stylesheet_imports_is_served(client):
    """`app.css` is only a list of `@import`s, and there is no build step. A
    part that is renamed or deleted leaves an import that 404s, and the browser
    then draws the app with that part's rules silently missing."""
    imports = re.findall(r'@import url\("(/css/[a-z-]+\.css)"\);', _read("app.css"))
    assert len(imports) == len(list((WEB_DIR / "css").glob("*.css"))) > 0
    for path in imports:
        assert client.get(path).status_code == 200, path


def test_the_g_shortcuts_reach_every_screen_and_the_help_sheet_says_the_same():
    """`g` then a letter goes to a screen. The letters live in `js/keys.js` and
    are listed for the reader in `index.html`; a screen with no letter cannot be
    reached from the keyboard, and a sheet that lists a different letter is a
    shortcut that does something other than what it says."""
    table = _read("js/keys.js").split("export const GO = {", 1)[1].split("};", 1)[0]
    go = dict(re.findall(r"(\w): '(\w+)'", table))
    assert sorted(go.values()) == sorted(VIEWS)
    sheet = _read("index.html").split('id="keys-help"', 1)[1].split("</dialog>", 1)[0]
    listed = re.findall(r"<kbd>g</kbd> <kbd>(\w)</kbd></td><td>([^<]+)</td>", sheet)
    labels = dict(re.findall(r'data-view="([a-z]+)"[^\n]*?<span>([^<]+)</span>',
                             _read("index.html")))
    assert {k: labels[v] for k, v in go.items()} == dict(listed)


def test_every_screen_has_help_and_every_help_heading_exists():
    """`help.json` is the app's help and the manual. A screen with no entry has
    a dead i in the top bar; a block whose `match` is no heading on its screen
    never gets its i, and nothing says so."""
    import json

    book = json.loads(_read("help.json"))
    assert list(book["screens"]) == VIEWS
    page = _read("index.html")
    for view, s in book["screens"].items():
        assert s["title"] and s["what"], view
        section = page.split(f'<section id="view-{view}"', 1)[1].split("</section>", 1)[0]
        headings = re.findall(r"<h2>([^<]+)</h2>", section)
        for b in s["blocks"]:
            assert b["name"] and b["text"], (view, b)
            if b["match"] and view != "playbook":
                assert b["match"] in headings, (view, b["match"], headings)
            # a block with no heading is found by a selector, which must exist
            at = b.get("at", "")
            if at.startswith("#"):
                assert f'id="{at[1:]}"' in section, (view, at)
            elif at.startswith("."):
                assert f'class="{at[1:]}' in section, (view, at)



def test_no_native_dialog_is_called_anywhere_in_the_front_end():
    """`prompt()`, `confirm()` and `alert()` block the page for anything driving
    the browser, cannot be styled, and cannot say what went wrong. The last one
    was the job-board prompt, replaced on 2026-12-11. Comments may name them;
    code may not call them."""
    calls = re.compile(r"(?<![\w.])(?:window\.)?(prompt|confirm|alert)\(")
    # Block comments, HTML comments, and line comments. The lookbehind keeps
    # the `//` of an address such as `http://127.0.0.1` from being read as one.
    comments = re.compile(r"/\*.*?\*/|<!--.*?-->|(?<![:\w])//[^\n]*", re.DOTALL)
    for path in sorted(WEB_DIR.rglob("*.js")) + sorted(WEB_DIR.glob("*.html")):
        code = comments.sub("", path.read_text(encoding="utf-8"))
        hit = calls.search(code)
        assert not hit, f"{path.name} calls {hit.group(1)}()"
