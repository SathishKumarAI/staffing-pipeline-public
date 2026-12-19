#!/usr/bin/env python
"""Measure the palette, in every theme, against the floors it claims to meet.

    python scripts/check_palette.py          # exit 1 if anything is below floor
    python scripts/check_palette.py -v       # print every number

Colour in this UI carries meaning — a tier gets a hue, severity gets a hue,
everything else is greyscale — so a palette that fails is not a cosmetic
problem. `WORKLOG.md` records that the tier colours were REJECTED as a chart
palette on measurement: tier 2 is a deliberate grey and reads as "no data", and
its purple and blue sat **1.2 ΔE apart under protanopia**, which is the same bar
to most readers with the commonest colour blindness.

That measurement was taken once, by hand, against the dark ground. A second
theme cannot inherit it — contrast is a ratio against the background, and the
background is exactly what changes. So this exists: the numbers are recomputed
for every theme in `web/css/tokens.css`, and a theme that does not clear the floors fails
the build rather than shipping.

## What is checked, and why that floor

- **Small-text contrast, 4.5:1.** WCAG AA under 18pt. Every greyscale token
  here is small text - hints, card meta, stat labels, table headers - and so
  is the tier chip, at 11px bold.
- **Chart lightness band, L* 40-75.** Marks of wildly different lightness read
  as a hierarchy that is not in the data.
- **Chart chroma floor, C* >= 20.** Below it a hue is a grey, and grey means
  "no data" in this UI.
- **Chart mark against its card, 3:1.** WCAG 1.4.11 for a graphical object.
  This one is GROUND-dependent, so it is exactly what a second theme cannot
  inherit.
- **Separation, dE >= 20 normal and >= 12 under protanopia and deuteranopia.**
  The failure that rejected the tier palette measured 1.2.

CVD simulation is Viénot, Brettel and Mollon (1999) on linear RGB, which is the
usual matrix pair for dichromat rendering. ΔE is CIE76 — cruder than CIEDE2000,
and chosen deliberately: it is easy to read, easy to check by hand, and errs
towards calling colours *more* similar than a modern metric would, so a palette
that clears this floor clears a stricter one too.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# The tokens moved out of app.css when it was split on 2026-12-11; app.css is
# now only the import order and holds no colour at all.
CSS = Path(__file__).resolve().parents[1] / "web" / "css" / "tokens.css"

# --- floors ------------------------------------------------------------------
TEXT_CONTRAST = 4.5
L_BAND = (40.0, 75.0)
CHROMA_MIN = 20.0
DELTA_NORMAL = 20.0
DELTA_CVD = 12.0
# WCAG 1.4.11: a graphical object needs 3:1 against what it sits on. Unlike the
# palette-internal checks this one is GROUND-dependent, so it is exactly what a
# second theme cannot inherit.
GRAPHIC_CONTRAST = 3.0

# Checked against the grounds they are ACTUALLY painted on, not a sweep of
# every combination — a floor asserted for a pairing that never renders is a
# failure you cannot act on, and one you will eventually silence.
#   page and panel: --base is the page, --mantle is every card and table frame
#   chip:           .tier N sits on --tierN-bg, 11px bold, which is small text
TEXT_TOKENS = ["--text", "--subtext", "--overlay"]
GROUNDS = ["--base", "--mantle"]
TIER_TOKENS = ["--tier1", "--tier2", "--tier3", "--tier4"]
# Each tier is read on its OWN ground since 2026-12-11: the chips are tinted
# pairs now, so one shared ground would measure a pairing that never renders.
TIER_GROUNDS = {t: f"{t}-bg" for t in TIER_TOKENS}
CHART_TOKENS = ["--chart-1", "--chart-2", "--chart-3", "--chart-4"]


# --- colour ------------------------------------------------------------------

def _hex(s: str) -> tuple[float, float, float]:
    s = s.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return tuple(int(s[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def _linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _srgb(c: float) -> float:
    c = max(0.0, min(1.0, c))
    return c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055


def luminance(rgb: tuple[float, float, float]) -> float:
    r, g, b = (_linear(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def lab(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    r, g, b = (_linear(c) for c in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 1.0
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else (7.787 * t) + 16 / 116

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def chroma(rgb: tuple[float, float, float]) -> float:
    _, a, b = lab(rgb)
    return (a * a + b * b) ** 0.5


def delta_e(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    la, aa, ba = lab(a)
    lb, ab, bb = lab(b)
    return ((la - lb) ** 2 + (aa - ab) ** 2 + (ba - bb) ** 2) ** 0.5


# Viénot, Brettel & Mollon (1999), applied to LINEAR rgb.
CVD = {
    "protanopia": ((0.152286, 1.052583, -0.204868),
                   (0.114503, 0.786281, 0.099216),
                   (-0.003882, -0.048116, 1.051998)),
    "deuteranopia": ((0.367322, 0.860646, -0.227968),
                     (0.280085, 0.672501, 0.047413),
                     (-0.011820, 0.042940, 0.968881)),
}


def simulate(rgb: tuple[float, float, float], kind: str) -> tuple[float, float, float]:
    r, g, b = (_linear(c) for c in rgb)
    m = CVD[kind]
    out = tuple(row[0] * r + row[1] * g + row[2] * b for row in m)
    return tuple(_srgb(c) for c in out)  # type: ignore[return-value]


# --- reading the stylesheet --------------------------------------------------

BLOCK_RE = re.compile(r"(?P<sel>[^{}]+)\{(?P<body>[^{}]*--[^{}]*)\}", re.DOTALL)
DECL_RE = re.compile(r"(--[a-z0-9-]+)\s*:\s*([^;]+);")


def themes(css: str) -> dict[str, dict[str, str]]:
    """Every token block, keyed by the theme it defines.

    A theme is any selector mentioning `:root`. The base block is "dark" here
    because that is what this app ships as; a block carrying `data-theme="x"`
    is theme x. Values referring to another token are resolved, one hop being
    all this palette uses.
    """
    # Where `@media (prefers-color-scheme: light)` starts and ends. BLOCK_RE
    # cannot see the wrapper - its selector group stops at the media query's
    # own brace - so the block inside it arrives looking like a bare
    # `:root:not([data-theme="dark"])`, with nothing saying it is the light
    # one. Found by balancing braces rather than by another regex, because
    # regexes do not balance.
    light_spans: list[tuple[int, int]] = []
    for mq in re.finditer(r"@media[^{]*prefers-color-scheme:\s*light[^{]*\{", css):
        depth, i = 1, mq.end()
        while i < len(css) and depth:
            depth += (css[i] == "{") - (css[i] == "}")
            i += 1
        light_spans.append((mq.end(), i))

    def in_light_media(pos: int) -> bool:
        return any(a <= pos < b for a, b in light_spans)

    found: dict[str, dict[str, str]] = {}
    for m in BLOCK_RE.finditer(css):
        sel = " ".join(m.group("sel").split())
        if ":root" not in sel:
            continue
        # A :not([data-theme="dark"]) guard CONTAINS the word dark, so a naive
        # search names the light block "dark" and then measures every theme
        # against a mixture of both. Strip the negations first, and let the
        # media query win outright - it is the more specific fact about the
        # block.
        positive = re.sub(r":not\([^)]*\)", "", sel)
        if in_light_media(m.start()):
            name = "light (system)"
        else:
            t = re.search(r'data-theme\s*=\s*"([a-z]+)"', positive)
            name = t.group(1) if t else "dark"
        block = found.setdefault(name, {})
        for k, v in DECL_RE.findall(m.group("body")):
            block[k] = v.strip()
    # The base block is the floor every other theme sits on top of.
    base = dict(found.get("dark", {}))
    for name, block in found.items():
        if name != "dark":
            merged = dict(base)
            merged.update(block)
            found[name] = merged
    for block in found.values():
        for k, v in list(block.items()):
            ref = re.fullmatch(r"var\((--[a-z0-9-]+)\)", v)
            if ref:
                block[k] = block.get(ref.group(1), v)
    return found


# --- the checks --------------------------------------------------------------

def check(theme: str, tok: dict[str, str], verbose: bool) -> list[str]:
    fail: list[str] = []

    def say(ok: bool, line: str) -> None:
        if verbose or not ok:
            print(f"  {'ok ' if ok else 'FAIL'}  {line}")

    missing = [t for t in TEXT_TOKENS + GROUNDS + TIER_TOKENS + list(TIER_GROUNDS.values())
               if t not in tok]
    if missing:
        return [f"{theme}: missing tokens {missing}"]

    print(f"\n{theme}")
    for t in TEXT_TOKENS:
        for g in GROUNDS:
            r = contrast(_hex(tok[t]), _hex(tok[g]))
            ok = r >= TEXT_CONTRAST
            say(ok, f"{t:<10} on {g:<10} {r:5.2f}:1")
            if not ok:
                fail.append(f"{theme}: {t} on {g} is {r:.2f}:1, floor {TEXT_CONTRAST}")

    # The tier chip is small bold text on a filled pill, so it needs the same
    # 4.5:1 as body copy. --tier2 is a DELIBERATE grey ("register once, do not
    # chase"), which is exactly why it is the one that drifts towards its own
    # background without anybody noticing.
    for t in TIER_TOKENS:
        g = TIER_GROUNDS[t]
        r = contrast(_hex(tok[t]), _hex(tok[g]))
        ok = r >= TEXT_CONTRAST
        say(ok, f"{t:<10} on {g:<10} {r:5.2f}:1")
        if not ok:
            fail.append(f"{theme}: {t} on {g} is {r:.2f}:1, "
                        f"floor {TEXT_CONTRAST}")

    chart = [tok[c] for c in CHART_TOKENS if c in tok]
    if len(chart) != len(CHART_TOKENS):
        fail.append(f"{theme}: chart tokens missing; found {len(chart)}")
        return fail

    rgbs = [_hex(c) for c in chart]
    for name, c in zip(CHART_TOKENS, rgbs, strict=True):
        ell = lab(c)[0]
        ch = chroma(c)
        ok_l = L_BAND[0] <= ell <= L_BAND[1]
        ok_c = ch >= CHROMA_MIN
        say(ok_l and ok_c, f"{name:<10} L* {ell:5.1f}  C* {ch:5.1f}")
        if not ok_l:
            fail.append(f"{theme}: {name} L* {ell:.1f} outside {L_BAND}")
        if not ok_c:
            fail.append(f"{theme}: {name} C* {ch:.1f} below {CHROMA_MIN} — reads as grey")

    for name, c in zip(CHART_TOKENS, rgbs, strict=True):
        r = contrast(c, _hex(tok["--mantle"]))
        ok = r >= GRAPHIC_CONTRAST
        say(ok, f"{name:<10} on --mantle   {r:5.2f}:1")
        if not ok:
            fail.append(f"{theme}: {name} on --mantle is {r:.2f}:1, "
                        f"floor {GRAPHIC_CONTRAST} — the bar disappears into its card")

    for i in range(len(rgbs)):
        for j in range(i + 1, len(rgbs)):
            d = delta_e(rgbs[i], rgbs[j])
            ok = d >= DELTA_NORMAL
            say(ok, f"dE {CHART_TOKENS[i][-1]}-{CHART_TOKENS[j][-1]} normal        {d:5.1f}")
            if not ok:
                fail.append(f"{theme}: chart {i + 1}/{j + 1} ΔE {d:.1f} < {DELTA_NORMAL}")
            for kind in CVD:
                d2 = delta_e(simulate(rgbs[i], kind), simulate(rgbs[j], kind))
                ok2 = d2 >= DELTA_CVD
                say(ok2, f"dE {CHART_TOKENS[i][-1]}-{CHART_TOKENS[j][-1]} {kind:<13} {d2:5.1f}")
                if not ok2:
                    fail.append(
                        f"{theme}: chart {i + 1}/{j + 1} ΔE {d2:.1f} under {kind} "
                        f"< {DELTA_CVD} — the failure that rejected the tier palette")
    return fail


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    found = themes(CSS.read_text(encoding="utf-8"))
    if not found:
        print("no :root token block found", file=sys.stderr)
        return 2

    fail: list[str] = []
    for name in sorted(found):
        fail += check(name, found[name], args.verbose)

    # The light palette has to be written twice - a media query cannot share a
    # block with an attribute selector - so the two drifting apart is the
    # obvious failure. A comment asking people not to is not a check.
    lights = [n for n in found if n.startswith("light")]
    if len(lights) == 2:
        a, b = (found[n] for n in lights)
        differ = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
        if differ:
            fail.append(f"{lights[0]} and {lights[1]} disagree on {differ}")
        else:
            print(f"{lights[0]} and {lights[1]} are identical, "
                  f"{len(a)} tokens")

    print()
    if fail:
        for f in fail:
            print("FAIL " + f, file=sys.stderr)
        return 1
    print(f"palette OK - {len(found)} theme(s), "
          f"text >= {TEXT_CONTRAST}:1, chart dE >= {DELTA_NORMAL} "
          f"and >= {DELTA_CVD} under protanopia and deuteranopia")
    return 0


if __name__ == "__main__":
    sys.exit(main())
