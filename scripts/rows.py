"""One row from any source: the field vocabulary, the normalisers, and `Record`.

The layer every reader writes into and everything in `crm_ingest.py` reads
from. Owns what a column is called, how a name/phone/email/company is
cleaned, and `to_record()`. Does NOT own reading a file (`readers/`) or
what happens to a record afterwards — identity, merge, flags and output stay
in `crm_ingest.py`. Moved out of it unchanged on 2026-10-31 (BACKLOG §23).
"""

from __future__ import annotations

import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from staffing.contacts import profile_url  # noqa: E402

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

# --- what each source calls each field --------------------------------------
# One vocabulary, many spellings. Left side is lowercased and stripped of
# punctuation before lookup, so "Recruiter Email" and "recruiter_email" are one
# entry. Anything not named here is kept verbatim in `extra`, never dropped:
# a column nobody mapped is a column somebody will ask about.
FIELD_ALIASES = {
    "name": "name", "recruiter name": "name", "recruiter_name": "name",
    "person name": "name", "full name": "name", "contact name": "name",
    "greeting name": "name",

    "title": "title", "recruiter title": "title", "role title": "title",
    "job title recruiter": "title", "designation": "title",

    "company": "company", "recruiter company": "company",
    "company from email": "company", "vendor": "company", "employer": "company",

    "email": "email", "recruiter email": "email", "email address": "email",
    "extracted email": "email", "from email": "email", "e mail": "email",

    "phone": "phone", "recruiter phone": "phone", "phone 1": "phone",
    "phone work": "phone", "phone direct": "phone", "phone office": "phone",
    "phone desk": "phone", "mobile": "phone", "phone mobile": "phone",
    "phone cell": "phone", "contact number": "phone",
    "phone 2": "phone_alt", "phone other": "phone_alt", "alt phone": "phone_alt",

    "linkedin": "linkedin", "linkedin url": "linkedin",
    "linkedin profile": "linkedin", "linkedin page": "linkedin",
    "extracted linkedin": "linkedin",

    "website": "website", "site": "website",
    "address": "address", "location": "location", "job location": "location",
    "skills": "skills", "ext": "ext", "extension": "ext",

    "call status": "status", "status": "status",
    "last called date": "last_called", "next follow up date": "next_follow_up",
    "follow up notes": "notes", "notes": "notes", "reason": "notes",
    "sent at": "last_contacted", "post date": "seen_at", "timestamp": "seen_at",
    "date": "seen_at",

    "role": "role", "job title": "role", "client name": "client",
    "rate": "rate", "job type": "job_type", "employment type": "job_type",
    "work model": "work_model", "duration": "duration",
    "experience required": "experience", "experience": "experience",
    "page url": "source_url", "job url": "source_url", "url": "source_url",
    "page title": "page_title",
}

# A person's own facts, stable across sightings. Only these can conflict.
PERSON_FIELDS = ["name", "title", "company", "email", "phone", "phone_alt",
                 "linkedin", "website", "address", "skills", "ext",
                 "status", "last_called", "next_follow_up", "notes",
                 "last_contacted"]

# Facts about one posting, which a recruiter has many of. Folding these into
# the person is what produced 26,371 "conflicts" on `seen_at` in the first run
# — a recruiter posting on forty days is not forty disagreements, it is forty
# postings. They go in `sightings`, one row each, and are excluded from the
# person-level conflict count entirely.
SIGHTING_FIELDS = ["role", "location", "rate", "job_type", "work_model",
                   "duration", "experience", "client", "seen_at",
                   "source_url", "page_title"]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
DIGITS_RE = re.compile(r"\d+")
# Addresses that identify a mailbox, not a person. Merging on one of these
# would fuse every recruiter at a firm into a single row.
ROLE_ADDRESS = re.compile(
    r"^(info|hr|jobs|careers|recruiting|recruitment|talent|contact|admin|support|"
    r"sales|hello|team|noreply|no-reply|donotreply|apply|resumes?|cv)@", re.I)


def norm_header(h: str) -> str:
    h = unicodedata.normalize("NFKD", str(h or "")).strip().lower()
    h = re.sub(r"[^a-z0-9]+", " ", h).strip()
    return h


def norm_email(raw: str) -> str:
    m = EMAIL_RE.search(str(raw or ""))
    return m.group(0).lower().strip(" .,;:<>()[]") if m else ""


def norm_phone(raw: str) -> str:
    """Last ten digits, or '' if there are not ten.

    An extension is not identity — `312 555 0144 EXT 424` and `(312) 555-0144`
    are one desk. Anything shorter than ten digits is a fragment, not a number,
    and merging on a fragment merges strangers.
    """
    digits = "".join(DIGITS_RE.findall(str(raw or "")))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits[-10:] if len(digits) >= 10 else ""


# Words that are never a person's name, and that the upstream LinkedIn post
# parser produced in quantity. Its "Recruiter Name" column is full of fragments
# lifted out of post prose — "send", "practices", "for your support." — because
# it took the words after a greeting. Measured here: 115 resolved people carried
# two or more different "names", and nearly all of the disagreements were these.
# Letting one through makes a record that looks populated and is not, which is
# worse than a blank: you only chase down a blank.
NAME_STOPWORDS = {
    "send", "sent", "comment", "comments", "practices", "practice", "thanks",
    "thank", "regards", "hi", "hello", "dear", "please", "share", "apply",
    "resume", "resumes", "cv", "urgent", "immediate", "need", "needed",
    "looking", "hiring", "position", "role", "job", "jobs", "contact",
    "email", "call", "reply", "interested", "details", "info", "support",
    "team", "note", "update", "yes", "no", "na", "n a", "none", "null", "tbd",
    "regard",                          # "Regard," - a sign-off, 89 rows of one
}

# Tools and skills. The linkedin_jobs exports filled their recruiter columns by
# pattern from the post, and some rows took the post's stack instead: name
# "LLMs", title "Chroma; Spark", firm "Weaviate". A value made ONLY of these
# words is a skills list; one tool word inside a real title ("Python Developer
# Recruiter") is still a title, which is why this is all-or-nothing.
TECH_TERMS = frozenset({
    "ai", "ml", "llm", "genai", "gpt", "rag", "nlp", "mlops", "openai", "claude",
    "langchain", "llamaindex", "huggingface", "transformers", "bert",
    "pinecone", "weaviate", "chroma", "chromadb", "faiss", "milvus", "qdrant",
    "python", "java", "scala", "golang", "javascript", "typescript", "sql",
    "nosql", "spark", "pyspark", "kafka", "databricks", "snowflake", "airflow",
    "hadoop", "hive", "dbt", "etl", "elt", "tensorflow", "pytorch", "keras",
    "sklearn", "pandas", "numpy", "mlflow", "kubeflow", "sagemaker", "bedrock",
    "vertex", "aws", "azure", "gcp", "docker", "kubernetes", "k8s", "terraform",
    "react", "angular", "tableau", "powerbi",
})
# Glue inside a skills list that is not itself a skill: "or Chroma DB",
# "GenAI tools".
TECH_FILLER = frozenset({"or", "and", "&", "with", "tools", "tool", "db", "stack"})


def is_tech_list(s: str) -> bool:
    """Is this value nothing but tools and skills — a stack, not a person?"""
    words = [w.strip(".-") for w in re.split(r"[\s,;/|()+]+", s.casefold())]
    words = [w for w in words if w and w not in TECH_FILLER]
    return bool(words) and all(w in TECH_TERMS or w.removesuffix("s") in TECH_TERMS
                               for w in words)
NAME_OK_RE = re.compile(r"^[A-Za-z][A-Za-z.\-']*(?:\s+[A-Za-z][A-Za-z.\-']*){0,3}$")

# Where a name stops and a job title starts. These files glue the two together
# constantly — "Maya Rao, Technical recruiter", "Arjun K Executive (TAG
# US)" — and the first pass at this simply threw all of them away, which cost
# 101 real names out of 162 in the best source in the set. Cutting at the title
# keeps the person.
TITLE_WORDS = {
    "recruiter", "recruitment", "recruiting", "resourcer", "sourcer",
    "executive", "manager", "lead", "head", "director", "consultant",
    "specialist", "associate", "analyst", "partner", "coordinator", "officer",
    "president", "vp", "ceo", "cto", "founder", "owner", "principal",
    "technical", "senior", "sr", "jr", "junior", "staffing", "talent",
    "acquisition", "tag", "us", "usa", "it", "hr", "bench", "sales", "delivery",
}
# Labels that introduce a phone number rather than a person.
LABEL_PREFIX_RE = re.compile(
    r"^\s*(direct|phone|mobile|cell|office|desk|tel|telephone|contact|ext|fax)\s*[:\-]",
    re.IGNORECASE)


def clean_name(raw: str) -> str:
    """Recover the person out of a name cell, or return ''.

    These cells are not names; they are whatever was on the line. Observed in
    the hand-maintained trackers: a non-breaking space between first and last,
    a title after a comma, pronouns in brackets, and rows that are a phone
    number under a "name" header. Each is handled rather than rejected — a name
    thrown away is a contact you cannot greet, and greeting people by name is
    the whole point of keeping the column.
    """
    s = str(raw or "").replace("\xa0", " ")
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s or LABEL_PREFIX_RE.match(s) or any(ch.isdigit() for ch in s):
        return ""                      # "Direct: 216-555-0190" is not a name
    s = re.sub(r"\([^)]*\)", " ", s)   # "(Her / She)", "(TAG US)"
    s = re.sub(r"\s+", " ", s).strip(" ,;|-")
    if not s:
        return ""
    # "Patel, Sam" is one person; "Maya Rao, Technical recruiter" is a
    # person and their title. Tell them apart by what follows the comma.
    if "," in s:
        head, tail = s.split(",", 1)
        tail_words = [w.strip(".").casefold() for w in tail.split()]
        if tail_words and any(w in TITLE_WORDS for w in tail_words):
            s = head.strip()
        elif len(head.split()) == 1 and len(tail.split()) == 1:
            s = f"{tail.strip()} {head.strip()}"
        else:
            s = head.strip()
    # "Arjun K Executive" — keep the words before the first title word.
    words = s.split()
    cut = len(words)
    for i, w in enumerate(words):
        if w.strip(".").casefold() in TITLE_WORDS:
            cut = i
            break
    s = " ".join(words[:cut]).strip(" .,-")
    return s


def looks_like_name(s: str) -> bool:
    """Is what is left plausibly a person's name?

    A name this rejects is left blank and shows up in the fill rate as missing,
    which is a question you can answer. A fragment it accepts is a wrong fact
    in a CRM field, which is one you never ask.
    """
    s = s.strip()
    if not (2 <= len(s) <= 60) or not NAME_OK_RE.match(s):
        return False
    words = [w.strip(".,'-").casefold() for w in s.split()]
    if any(w in NAME_STOPWORDS for w in words) or is_tech_list(s):
        return False
    return not s.endswith(".")            # "practices." — a sentence end


def norm_name(raw: str) -> str:
    s = clean_name(raw)
    if not looks_like_name(s):
        return ""
    # "sampath" is a real name in these files and was being dropped for being
    # lowercase. Title-casing it is a display fix, not a claim about the person.
    return s.title() if s.islower() else s


# Prose that means a job description landed in a field meant for a firm or a
# job title. 61 company cells in this set were the opening line of a posting.
PROSE_RE = re.compile(
    r"\b(we are|we're|seeking|looking for|responsible for|you will|must have|"
    r"required|requirements|experience with|expertise|ability to|job description|"
    r"familiarity with|fluency in)\b",
    re.IGNORECASE)


def undouble(s: str) -> str:
    """`US IT RecruiterUS IT Recruiter` is one title, written twice.

    220 title cells in this set are an exact concatenation of the same string
    with itself — an upstream export bug. Halving it is safe precisely because
    the test is exact equality of the two halves: a real title that happens to
    repeat a word is untouched.
    """
    s = s.strip()
    half = len(s) // 2
    if len(s) >= 6 and len(s) % 2 == 0 and s[:half] == s[half:]:
        return s[:half].strip()
    return s


# A street address, recognised rather than assumed: a US ZIP, or "City, ST".
ZIP_OR_CITY_STATE = re.compile(
    r"\b\d{5}(?:-\d{4})?\b"                                    # 08830, 75019-1234
    r"|\b[A-Z][a-zA-Z.\-]+(?:\s+[A-Z][a-zA-Z.\-]+)*,\s*[A-Z]{2}\b")   # Iselin, NJ


STREET_RE = re.compile(
    r"(?:blvd|boulevard|street|st\.|ave|avenue|road|rd\.|suite|ste\.?|floor|"
    r"drive|dr\.|lane|ln\.|parkway|pkwy|highway|hwy|route)", re.IGNORECASE)


def clean_address(raw: str) -> str:
    """The address out of a cell that is often a whole pasted signature.

    18 of the 31 address cells in this set are a numbered signature block —
    `41. Vikram Joshi | Technical Recruiter | Xchange Software Inc | 10
    Austin Avenue, Iselin, NJ 08830` — because somebody pasted a mail footer
    into a spreadsheet column. Taking the segment that actually carries a ZIP
    or a "City, ST" keeps the address and drops the rest; when no segment does,
    the field is left empty and the raw cell is kept in `extra`.

    An address column holding a person's name and job title is worse than an
    empty one: it renders under a heading that says Where.
    """
    s = re.sub(r"\s+", " ", str(raw or "").replace(" ", " ")).strip()
    if not s:
        return ""
    parts = [x.strip() for x in s.split("|") if x.strip()] or [s]
    hits = [x for x in parts if ZIP_OR_CITY_STATE.search(x)]
    if not hits:
        return ""
    best = max(hits, key=len)
    best = re.sub(r"^\d+[.)]\s*", "", best)        # the leading "41."
    return best[:120]


def clean_title(raw: str, name: str = "") -> str:
    """The job title, out of a LinkedIn headline.

    These cells are headlines, not titles: `Nadia Kapoor | Technical
    Recruiter`, and the same person appears elsewhere as `Nadia Kapoor ||
    Technical Recruiter`. Two spellings of one fact counted as a disagreement
    and put the record on the "sources disagree" list for no reason, which is
    how a review queue becomes noise nobody reads.

    So: collapse the separators, drop the segment that is just the person's own
    name, and drop any segment that is prose rather than a title.
    """
    s = re.sub(r"\s*\|+\s*", " | ", undouble(str(raw or "").strip()))
    if not s:
        return ""
    parts = [p.strip() for p in s.split("|") if p.strip()]
    if name:
        low = name.casefold()
        parts = [p for p in parts if p.casefold() != low and not p.casefold().startswith(low)]
    parts = [p for p in parts
             if not PROSE_RE.search(p) and len(p) <= 80 and not is_tech_list(p)]
    return " | ".join(parts[:2])       # a headline lists five things; two is a title


def clean_company(raw: str) -> str:
    """The firm, or '' when the cell holds something else.

    Two real shapes here. A LinkedIn headline — `ConfigUSA | W2 Expert |
    LinkedIn Sourcing Specialist | …` — where the firm is the first segment and
    the rest is self-description. And the first line of a job advert, which is
    not a company at all.

    Returning '' is not losing the value: the raw cell is kept in `extra`, and
    the email domain then supplies a company that is at least a fact.
    """
    s = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not s:
        return ""
    if "|" in s:
        s = s.split("|", 1)[0].strip()
    if PROSE_RE.search(s) or is_tech_list(s):
        return ""
    # A postal address is not a firm, and neither is a list of phone numbers.
    # 56 of these cells held one or the other, and they reached the Recruiters
    # screen as company names: "Kiran, 6055550181/207".
    if ZIP_OR_CITY_STATE.search(s) or STREET_RE.search(s):
        return ""
    if len(re.sub(r"[^0-9]", "", s)) >= 7:
        return ""
    # A firm name is a name, not a sentence. Twelve words is generous for
    # "Mankind America Staffing and Consulting Services Private Limited".
    if len(s) > 80 or len(s.split()) > 12:
        return ""
    return s


def norm_company(raw: str) -> str:
    s = re.sub(r"\s+", " ", str(raw or "")).strip()
    s = re.sub(r"[.,]?\s*\b(inc|llc|ltd|corp|corporation|co|company|"
               r"technologies|technology|solutions|services|group|systems|"
               r"consulting|staffing|pvt|private|limited)\b\.?", "", s, flags=re.I)
    return re.sub(r"[^a-z0-9]+", "", s.lower())


# --- one row from any source ------------------------------------------------

@dataclass
class Record:
    source: str
    fields: dict[str, str] = field(default_factory=dict)
    extra: dict[str, str] = field(default_factory=dict)


# LinkedIn's own Connections export (Settings, Data privacy, Get a copy of your
# data). Its "URL" is the person's profile and its "Position" is their job, where
# in the job-post exports "url" is the post and a position is the role pitched.
# So these spellings mean this only in a file that has "Connected On". Without
# it, 5,705 of 5,835 connections had no name and no profile and were dropped as
# unidentifiable; the 130 with an address came in nameless (2026-12-18).
CONNECTIONS_ALIASES = {"first name": "first_name", "last name": "last_name",
                       "url": "linkedin", "position": "title"}


def to_record(source: str, header: list[str], row: list[str]) -> Record | None:
    rec = Record(source=source)
    aliases = ({**FIELD_ALIASES, **CONNECTIONS_ALIASES}
               if "connected on" in {norm_header(h) for h in header} else FIELD_ALIASES)
    for h, v in zip(header, row, strict=False):
        v = str(v or "").strip()
        if not v:
            continue
        key = aliases.get(norm_header(h))
        if key is None:
            if h.strip():
                rec.extra[h.strip()] = v
            continue
        # A file with several phone columns maps them all onto phone/phone_alt;
        # keep the first and demote the rest rather than losing them.
        if key in rec.fields and rec.fields[key] != v:
            if key == "phone":
                rec.fields.setdefault("phone_alt", v)
            else:
                rec.extra[f"{h.strip()} (dup)"] = v
            continue
        rec.fields[key] = v
    first, last = rec.fields.pop("first_name", ""), rec.fields.pop("last_name", "")
    if first or last:
        rec.fields.setdefault("name", f"{first} {last}".strip())
    rec.fields["email"] = norm_email(rec.fields.get("email", ""))
    rec.fields["name"] = norm_name(rec.fields.get("name", ""))
    rec.fields["linkedin"] = profile_url(rec.fields.get("linkedin", ""))
    raw_title = rec.fields.get("title", "")
    rec.fields["title"] = clean_title(raw_title, rec.fields["name"])
    if raw_title and not rec.fields["title"]:
        rec.extra.setdefault("title (unparsed)", raw_title)
    raw_address = rec.fields.get("address", "")
    rec.fields["address"] = clean_address(raw_address)
    if raw_address and not rec.fields["address"]:
        rec.extra.setdefault("address (unparsed)", raw_address)
    raw_company = rec.fields.get("company", "")
    rec.fields["company"] = clean_company(raw_company)
    if raw_company and not rec.fields["company"]:
        # Nothing is thrown away — it just stops pretending to be a company.
        rec.extra.setdefault("company (unparsed)", raw_company)
    # The same number under two headers is one number. 34 records carried it as
    # both phone and phone_alt, formatted differently, which reads on screen as
    # two ways to call somebody who has one.
    if norm_phone(rec.fields.get("phone_alt", "")) == norm_phone(rec.fields.get("phone", "")):
        rec.fields.pop("phone_alt", None)
    if not any(rec.fields.get(k) for k in ("email", "name", "phone", "linkedin")):
        return None                       # nothing that could identify a person
    return rec
