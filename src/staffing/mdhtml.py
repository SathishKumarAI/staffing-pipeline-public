"""This repo's Markdown as HTML, for the Docs screen. A small subset, on purpose.

Owns: turning one doc's text into HTML the page can show. Does not own which
docs exist (`handbook.py`) or how they are served (`routes/docs.py`).

What it reads: headings, paragraphs, `-` and `1.` lists, pipe tables, fenced
code, inline code, **bold**, *italic* and [links](x). That is what the docs in
this repo use; anything else shows as its plain text.

Safety, which is the reason this is server-side Python and has tests: every
piece of text is HTML-escaped BEFORE any markup is added, so a doc that holds
`<script>` shows the word. A link becomes a link only for `https://`,
`http://` or a relative `.md` path (which the screen opens in place); a
`javascript:` URL or anything else stays text. A ```mermaid block is shown as
its source: the owner chose no diagram rendering for this repo (2026-12-18).
No network import.
"""

from __future__ import annotations

import html
import posixpath
import re

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^(\s*)[-*]\s+(.*)$")
_NUMBER = re.compile(r"^(\s*)\d+[.)]\s+(.*)$")
_FENCE = re.compile(r"^\s*(```|~~~)(.*)$")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_CODE = re.compile(r"`([^`]+)`")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


def _link(text: str, url: str, base: str) -> str:
    """A web link, a button that opens another doc here, or the text alone.

    A doc link is a button because the app's one click listener reads buttons
    (`main.js`). Its path is resolved against the folder of the doc it is in
    (`base`), as a Markdown viewer would; one that climbs out of the repo stays
    text, and the server refuses a path it did not list either way."""
    raw = html.unescape(url)
    if raw.startswith(("https://", "http://")):
        return (f'<a href="{html.escape(raw, quote=True)}" target="_blank" '
                f'rel="noreferrer">{text}</a>')
    path = raw.split("#", 1)[0]
    if path.endswith(".md") and ":" not in path:
        path = posixpath.normpath(posixpath.join(posixpath.dirname(base), path))
        if path.startswith(".."):
            return text
        return (f'<button type="button" class="linklike" '
                f'data-doc="{html.escape(path, quote=True)}">{text}</button>')
    return text


def inline(text: str, base: str = "") -> str:
    """One line of text: escape, then code spans, links, bold, italic.

    Code spans are lifted out first so `**` inside one is not made bold."""
    out = html.escape(text, quote=False)
    spans: list[str] = []

    def keep(m: re.Match) -> str:
        spans.append(f"<code>{m.group(1)}</code>")
        return f"\x00{len(spans) - 1}\x00"

    out = _CODE.sub(keep, out)

    out = _LINK.sub(lambda m: _link(m.group(1), m.group(2), base), out)
    out = _BOLD.sub(r"<strong>\1</strong>", out)
    out = _ITALIC.sub(r"<em>\1</em>", out)
    return re.sub("\x00(\\d+)\x00", lambda m: spans[int(m.group(1))], out)


def _cells(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    # A pipe inside a code span (`a|b`) is rare in these docs and splits wrongly;
    # the cell still shows its text.
    return [c.strip() for c in s.split("|")]


def render(text: str, base: str = "") -> str:
    """`base` is the doc's own path from the repo root, for its relative links."""
    lines = text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    para: list[str] = []
    i = 0

    def flush() -> None:
        if para:
            out.append(f"<p>{inline(' '.join(para), base)}</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        fence = _FENCE.match(line)
        if fence:
            flush()
            lang = fence.group(2).strip()
            body = []
            i += 1
            while i < len(lines) and not _FENCE.match(lines[i]):
                body.append(lines[i])
                i += 1
            note = ('<p class="meta">A diagram, shown as its source.</p>'
                    if lang == "mermaid" else "")
            out.append(f"{note}<pre><code>{html.escape(chr(10).join(body))}</code></pre>")
            i += 1
            continue
        h = _HEADING.match(line)
        if h:
            flush()
            n = len(h.group(1))
            out.append(f"<h{n}>{inline(h.group(2).strip(), base)}</h{n}>")
            i += 1
            continue
        if line.strip().startswith("|") and i + 1 < len(lines) and _TABLE_RULE.match(lines[i + 1]):
            flush()
            head = _cells(line)
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            th = "".join(f"<th>{inline(c, base)}</th>" for c in head)
            trs = "".join("<tr>" + "".join(f"<td>{inline(c, base)}</td>" for c in r) + "</tr>"
                          for r in rows)
            out.append(f'<div class="scroll"><table><thead><tr>{th}</tr></thead>'
                       f"<tbody>{trs}</tbody></table></div>")
            continue
        item = _BULLET.match(line) or _NUMBER.match(line)
        if item:
            flush()
            tag = "ul" if _BULLET.match(line) else "ol"
            items: list[str] = []
            while i < len(lines):
                m = (_BULLET if tag == "ul" else _NUMBER).match(lines[i])
                if m:
                    items.append(m.group(2))
                elif lines[i].strip() and lines[i].startswith((" ", "\t")) and items:
                    items[-1] += " " + lines[i].strip()       # a wrapped item
                else:
                    break
                i += 1
            lis = "".join(f"<li>{inline(x, base)}</li>" for x in items)
            out.append(f"<{tag}>{lis}</{tag}>")
            continue
        if not line.strip():
            flush()
        elif line.strip() in ("---", "***"):
            flush()
            out.append("<hr>")
        else:
            para.append(line.strip())
        i += 1
    flush()
    return "\n".join(out)


def title(text: str, fallback: str) -> str:
    """The first heading, or the file name."""
    for line in text.splitlines():
        h = _HEADING.match(line)
        if h:
            return h.group(2).strip().strip("`")
    return fallback


if __name__ == "__main__":
    assert "<script>" not in render("<script>alert(1)</script>")
    assert "&lt;script&gt;" in render("<script>alert(1)</script>")
    for bad in ("[x](javascript:alert(1))", "[x](data:text/html,hi)", "[x](c:/a.md)"):
        assert "<a" not in render(bad) and "<button" not in render(bad), bad
    assert 'data-doc="docs/LAYOUT.md"' in render("[map](docs/LAYOUT.md)")
    assert 'data-doc="src/staffing/README.md"' in render("[a](../src/staffing/README.md)",
                                                         "docs/LAYOUT.md")
    assert 'data-doc="docs/ARCHITECTURE.md"' in render("[a](ARCHITECTURE.md)", "docs/LAYOUT.md")
    assert "<button" not in render("[up](../../x.md)", "docs/LAYOUT.md")
    assert 'href="https://a.example/"' in render("[a](https://a.example/)")
    assert render("`**not bold**`") == "<p><code>**not bold**</code></p>"
    t = render("| A | B |\n|---|---|\n| 1 | **2** |")
    assert "<th>A</th>" in t and "<td><strong>2</strong></td>" in t
    assert render("- one\n  wrapped\n- two") == "<ul><li>one wrapped</li><li>two</li></ul>"
    assert render("1. a\n2. b").startswith("<ol>")
    m = render("```mermaid\nflowchart TD\n  A --> B\n```")
    assert "diagram" in m and "A --&gt; B" in m
    assert title("intro\n# Layout: where\n", "x.md") == "Layout: where"
    print("mdhtml self-check ok")
