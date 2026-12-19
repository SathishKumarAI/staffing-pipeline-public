"""Your work-status dates and checklist, for the Status screen.

Owns: the dates that follow from your settings (`key_dates`), and which
checklist items apply to your stage (`items_for`). Does not own the checklist's
words or sources (`web/checklist.json`), the settings (`settings.py`), or which
items you ticked (`checklist_done` table, `routes/status.py`).

Every rule here is from a government page named in `checklist.json`, and the
screen says it is general information to confirm with your DSO. The numbers:

| Rule | Value | Source key |
|---|---|---|
| OPT filing window | 90 days before to 60 days after the program end date | `uscis-pm` |
| Unemployment on OPT | 90 days in total | `sits-opt` |
| Unemployment on STEM OPT | 150 days in total, the 90 included | `uscis-stem` |
| STEM OPT filing | up to 90 days before the OPT EAD expires | `uscis-stem` |
| H-1B registration | in March | `uscis-h1b-reg` |

A date you have not given is not guessed: the matching row says what to fill
in instead. No network import.
"""

from __future__ import annotations

from datetime import date, timedelta

OPT_BEFORE, OPT_AFTER = 90, 60
STEM_BEFORE = 90
LIMITS = {"opt": 90, "stem_opt": 150}
WARN_DAYS_LEFT = 30         # unemployment days left at or under this is a warning
STUDENT = ("f1", "cpt", "opt", "stem_opt")


def _row(what: str, day: date | None, source: str, today: date, note: str = "") -> dict:
    return {"what": what, "date": day.isoformat() if day else "", "source": source,
            "days": (day - today).days if day else None, "note": note}


def key_dates(s: dict, today: date) -> dict:
    """The dates and limits that follow from your settings, and any warnings."""
    visa = s.get("visa", "")
    rows: list[dict] = []
    warnings: list[str] = []
    out: dict = {"rows": rows, "warnings": warnings, "limit": None, "left": None}
    end = date.fromisoformat(s["program_end"]) if s.get("program_end") else None
    ead = date.fromisoformat(s["opt_end"]) if s.get("opt_end") else None

    if visa in ("f1", "cpt"):
        if end:
            opens, closes = end - timedelta(days=OPT_BEFORE), end + timedelta(days=OPT_AFTER)
            rows.append(_row("OPT filing window opens", opens, "uscis-pm", today))
            rows.append(_row("Program end date", end, "uscis-pm", today))
            rows.append(_row("OPT filing window closes", closes, "uscis-pm", today))
            if opens <= today <= closes:
                warnings.append(f"Your OPT filing window is open until {closes.isoformat()}.")
            elif today > closes:
                warnings.append("The OPT filing window for this program end date has closed. "
                                "Ask your DSO.")
        else:
            rows.append(_row("Program end date", None, "uscis-pm", today,
                             "Give the program end date from your I-20 to see your OPT window."))

    if visa in LIMITS:
        limit = LIMITS[visa]
        left = max(0, limit - int(s.get("unemployed_days") or 0))
        out.update(limit=limit, left=left)
        if left <= WARN_DAYS_LEFT:
            warnings.append(f"{left} of {limit} unemployment days left. Talk to your DSO now.")
        if ead:
            rows.append(_row("OPT or STEM OPT EAD ends", ead, "uscis-stem", today))
            if visa == "opt":
                stem = ead - timedelta(days=STEM_BEFORE)
                rows.append(_row("STEM OPT filing opens, if your degree is STEM", stem,
                                 "uscis-stem", today))
                if stem <= today < ead:
                    warnings.append("If your degree is STEM, your STEM OPT filing window is open "
                                    f"until your EAD ends on {ead.isoformat()}.")
        else:
            rows.append(_row("OPT or STEM OPT EAD ends", None, "uscis-stem", today,
                             "Give the end date on your EAD to see the STEM OPT window."))

    if visa in STUDENT:
        march = date(today.year + (today.month > 3), 3, 1)
        rows.append(_row("H-1B cap registration (month)", march, "uscis-h1b-reg", today,
                         "USCIS announces the exact days each year. The employer registers you."))

    rows.sort(key=lambda r: (r["date"] == "", r["date"]))
    return out


def items_for(visa: str, items: list[dict], degree: str = "") -> list[dict]:
    """The checklist items for your stage, and the ones for everybody. An item
    with `degrees` shows only for those degrees: "another 12 months of OPT at a
    higher level" means nothing to someone finishing a bachelor's."""
    return [i for i in items if ("all" in i["stages"] or visa in i["stages"])
            and (not i.get("degrees") or degree in i["degrees"])]


if __name__ == "__main__":
    t = date(2026, 12, 18)
    k = key_dates({"visa": "f1", "program_end": "2027-01-15"}, t)
    whats = [r["what"] for r in k["rows"]]
    assert whats[0] == "OPT filing window opens" and k["rows"][0]["date"] == "2026-10-17"
    assert any("window is open" in w for w in k["warnings"])
    k = key_dates({"visa": "opt", "opt_end": "2027-02-01", "unemployed_days": 70}, t)
    assert (k["limit"], k["left"]) == (90, 20) and any("20 of 90" in w for w in k["warnings"])
    assert any(r["what"].startswith("STEM OPT filing opens") for r in k["rows"])
    k = key_dates({"visa": "stem_opt", "unemployed_days": 10}, t)
    assert (k["limit"], k["left"]) == (150, 140) and not k["warnings"]
    k = key_dates({"visa": "citizen"}, t)
    assert k["rows"] == [] and k["limit"] is None
    assert key_dates({"visa": "opt"}, t)["rows"][-1]["date"] == ""      # blanks go last
    assert [i["id"] for i in items_for("opt", [{"id": "a", "stages": ["all"]},
                                                {"id": "b", "stages": ["f1"]},
                                                {"id": "c", "stages": ["opt"]}])] == ["a", "c"]
    phd = [{"id": "d", "stages": ["opt"], "degrees": ["phd"]}]
    assert items_for("opt", phd, "phd") and not items_for("opt", phd, "bachelors")
    print("studentstatus self-check ok")
