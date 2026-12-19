"""One pay figure as the W2 salary it is roughly worth.

Owns: the arithmetic that puts an hourly C2C rate, an hourly W2 rate and a
salary on one line, and the sentence that says how.
Does not own: storing an offer (`routes/submissions.py`), or advice on which
to take (the Playbook's negotiation section).

Why it exists: offers were compared at rate times 2,080 hours, whatever the
terms. That ranks $80 an hour on C2C above a $160,000 salary, and it is not:
on C2C nobody pays you for a holiday, and you pay the half of Social Security
and Medicare that an employer pays on W2.

It makes two adjustments and only two, because they are the two that can be
stated without knowing your life:

  unpaid weeks   an hourly contract pays for hours worked. `WORK_WEEKS` of 52.
  employer tax   on C2C or 1099 you pay the employer's 7.65 percent yourself.

It does NOT count health insurance, a retirement match, the cost of running a
company, or income tax, and `how` says so every time. The 7.65 percent is
applied to all of it; above the Social Security wage base the true figure is
lower, so a high C2C rate is worth slightly more than this says.
General information, not tax advice.

No network import. `python -m staffing.payterms` runs its self-check.
"""

from __future__ import annotations

import math
import re

from .constants import EMPLOYER_PAYROLL_TAX, HOURS_PER_WEEK, MAX_PAY, WORK_WEEKS

# Terms under which you are not an employee, so the employer's half is yours.
# "contractor" alone is not on the list: "W2 contractor" is an employee.
SELF_RE = re.compile(r"(?i)\b(c2c|corp[\s-]*to[\s-]*corp|1099|independent\s+contractor)\b")
BASES = ("hourly", "salary")


def number(value: object) -> float:
    """Dollars from what was typed. `float()` accepts "inf" and "nan"; this
    does not, and nothing at or below zero or past `MAX_PAY` is pay."""
    try:
        pay = float(str(value or "").replace("$", "").replace(",", "").strip())
    except ValueError as e:
        raise ValueError("pay must be a number of dollars, for example 80 or 165000") from e
    if not math.isfinite(pay) or not 0 < pay <= MAX_PAY:
        raise ValueError(f"pay must be more than 0 and at most {MAX_PAY:,}")
    return pay


def comparable(pay: float, basis: str, terms: str = "") -> dict:
    """`{"comparable": dollars a year, "self_employed": bool, "how": sentence}`."""
    if basis not in BASES:
        raise ValueError("basis must be hourly or salary")
    own = bool(SELF_RE.search(terms or ""))
    if basis == "salary" and not own:
        return {"comparable": round(pay), "self_employed": False, "how": "A salary, as stated."}
    gross = pay if basis == "salary" else pay * HOURS_PER_WEEK * WORK_WEEKS
    steps = [] if basis == "salary" else [
        f"{HOURS_PER_WEEK} hours for {WORK_WEEKS} weeks, because an hourly contract "
        f"does not pay for time off"]
    if own:
        gross *= 1 - EMPLOYER_PAYROLL_TAX
        steps.append(f"less {EMPLOYER_PAYROLL_TAX:.2%} for the Social Security and Medicare "
                     f"an employer pays on W2")
    elif not (terms or "").strip():
        steps.append("counted as W2, because no terms were given")
    said = "; ".join(steps)
    # Not str.capitalize(): it lowers every other letter, and "W2" became "w2".
    return {"comparable": round(gross), "self_employed": own,
            "how": said[:1].upper() + said[1:] + ". Health insurance and a retirement "
                   "match are not counted."}


def _demo() -> None:
    assert comparable(160_000, "salary", "full time")["comparable"] == 160_000
    w2 = comparable(80, "hourly", "W2")
    assert w2["comparable"] == 80 * 40 * 48 == 153_600 and not w2["self_employed"]
    c2c = comparable(80, "hourly", "C2C")
    assert c2c["comparable"] == round(153_600 * (1 - 0.0765)) == 141_850 and c2c["self_employed"]
    # The point of the file: $80 on C2C is below a $160,000 salary, not above.
    assert c2c["comparable"] < 160_000 < 80 * 2080
    for said in ("corp to corp", "Corp-to-Corp", "1099", "independent contractor"):
        assert comparable(80, "hourly", said)["self_employed"], said
    for said in ("W2 with benefits", "W2 contractor", "full time"):
        assert not comparable(80, "hourly", said)["self_employed"], said
    assert "no terms were given" in comparable(80, "hourly", "")["how"]
    assert c2c["how"].startswith("40 hours") and "on W2." in c2c["how"]   # capitals kept
    assert comparable(150_000, "salary", "1099")["comparable"] == round(150_000 * 0.9235)
    assert number("$165,000") == 165_000 and number(" 80 ") == 80
    for bad in ("inf", "nan", "0", "-5", "abc", "", "1e9"):
        try:
            number(bad)
        except ValueError:
            pass
        else:                                         # pragma: no cover
            raise AssertionError(f"{bad!r} was accepted as pay")
    try:
        comparable(80, "daily")
    except ValueError:
        pass
    else:                                             # pragma: no cover
        raise AssertionError("an unknown basis was accepted")
    print("payterms self-check ok")


if __name__ == "__main__":
    _demo()
