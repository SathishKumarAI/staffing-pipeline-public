"""A skills list is not a recruiter (BACKLOG §24).

The `linkedin_jobs_*.xlsx` exports filled their recruiter columns by pattern
from the post, and several rows took the post's stack instead: name `LLMs`,
title `Chroma; Spark`, firm `Weaviate`. 129 rows of that one person reached
the Recruiters screen as "LLMs Weaviate". The rows below are those shapes,
copied from the real files.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from rows import is_tech_list, to_record  # noqa: E402

HEADER = ["Recruiter Name", "Recruiter Title", "Recruiter Company", "Recruiter Email"]


def _rec(name, title, company, email="x@acme-staffing.com"):
    return to_record("linkedin_jobs.xlsx", HEADER, [name, title, company, email])


def test_a_skills_list_in_the_recruiter_columns_files_nobody_by_it():
    r = _rec("LLMs", "Chroma; Spark", "Weaviate")
    assert (r.fields["name"], r.fields["title"], r.fields["company"]) == ("", "", "")
    # Kept, never dropped: a value nobody can trace is a value nobody can fix.
    assert r.extra["title (unparsed)"] == "Chroma; Spark"
    assert r.extra["company (unparsed)"] == "Weaviate"


def test_a_real_first_name_survives_beside_a_bad_title_and_firm():
    r = _rec("Divya", "Chroma", "Python")
    assert r.fields["name"] == "Divya"
    assert (r.fields["title"], r.fields["company"]) == ("", "")
    r = _rec("Rohan P", "or Chroma DB", "GenAI tools")
    assert r.fields["name"] == "Rohan P"
    assert (r.fields["title"], r.fields["company"]) == ("", "")


def test_a_sign_off_is_not_a_name():
    assert _rec("Regard", "Senior Sales Associate", "").fields["name"] == ""


def test_real_titles_and_firms_that_mention_a_tool_are_kept():
    # One tool word inside a real title is a title. Only a value made ENTIRELY
    # of tool words is a skills list.
    for value in ("Python Developer Recruiter", "Spark Hire", "Data & AI Recruiter",
                  "TEKsystems", "Senior Technical Recruiter"):
        assert not is_tech_list(value), value
    r = _rec("Dana Lee", "AI/ML Technical Recruiter", "Python Staffing Inc")
    assert r.fields["title"] == "AI/ML Technical Recruiter"
    assert r.fields["company"] == "Python Staffing Inc"


def test_a_requirement_line_is_not_a_firm():
    # Measured: clearing "Python" let the next source's value through, and it
    # was the advert's requirement line.
    r = _rec("Divya", "", "Fluency in Python and familiarity with APIs")
    assert r.fields["company"] == ""


CONNECTIONS = ["First Name", "Last Name", "URL", "Email Address", "Company", "Position",
               "Connected On"]


def test_a_linkedin_connection_files_its_name_profile_and_title():
    """LinkedIn's Connections export: 5,705 of 5,835 rows were dropped as
    unidentifiable, because "URL" read as a post and the name was split."""
    r = to_record("Connections.xlsx", CONNECTIONS,
                  ["Dana", "Lee", "https://www.linkedin.com/in/dana-lee-1", "",
                   "Acme Staffing", "Senior Technical Recruiter", "46078"])
    assert r is not None
    assert (r.fields["name"], r.fields["linkedin"], r.fields["title"]) == (
        "Dana Lee", "https://www.linkedin.com/in/dana-lee-1", "Senior Technical Recruiter")


def test_url_and_position_keep_their_old_meaning_outside_a_connections_export():
    r = to_record("linkedin_jobs.xlsx", ["Name", "URL", "Position"],
                  ["Dana Lee", "https://jobs.example/1", "ML Engineer"])
    assert r.fields["source_url"] == "https://jobs.example/1"
    assert not r.fields.get("linkedin") and not r.fields.get("title")
