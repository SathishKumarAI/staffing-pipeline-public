"""Does the resume say what the job post asks for? Word matching, nothing more.

Owns: pulling the keywords out of a job post or a recruiter's message, checking
each against the resume text, and reading the facts a recruiter states in
passing (rate, where, how long, on what terms).
Does not own: the resume text (the `resume` table) or the route (`routes/profile.py`).

This is what an applicant tracking system does first: it looks for the words.
It does not know that "PyTorch" implies "deep learning", and neither does this.
A missing keyword means the WORD is missing, which is the thing to fix.

Two kinds of keyword, and only the first is scored:
  skill     a tool or skill from SKILLS, or a word that looks technical.
  acronym   capitals this check does not know ("FDE", "SME"). It may be a
            skill or a team name; nothing here can tell, so it is shown apart.
  repeated  any other word the post says three times. Run on three real posts
            on 2026-12-12 this rule alone returned "quickly", "benefit" and
            "shape" beside "insurance": it cannot tell a domain from filler,
            so it is shown apart and kept out of the percentage.

No network import and no model, like `paste.py`: it reads text you pasted.
"""

from __future__ import annotations

import re
from typing import Any

# Words that fill every job post and name no skill. Used for membership only,
# never iterated, so a frozenset is safe here.
STOP = frozenset("""
a an the and or but if of to in on at by for with from as is are was were be been being this that
these those it its we our you your they their he she will would can could should must may might
have has had do does did not no so than then there here who whom which what when where why how all
any both each few more most other some such only own same too very just also about above after
again against below between into through during before under over out up down off across per via
etc eg ie us them him her his hers ours yours while because since until although though either
neither whether one two three first second many much every ever even often always never really
experience experienced years year work working team teams ability able strong strongly excellent
good great required requirements requirement preferred plus bonus nice role roles position job
jobs opportunity opportunities candidate candidates client clients company companies looking
seeking need needs needed including include includes using use used knowledge understanding
skills skill responsibilities responsibility qualifications qualification minimum least proven
track record hands hands-on well new within related relevant based level senior junior lead staff
principal mid full time part contract hire hiring remote hybrid onsite on-site location locations
pay rate salary range compensation benefits benefit month months week weeks day days hour hours
please thanks thank regards hi hello dear best interested resume apply send share let know call
email phone available availability immediately start duration long term short equal employer
employment applicant applicants degree bachelor bachelors master masters phd graduate computer
science engineering engineer engineers developer developers development build building built
design designing develop developing deliver delivering support supporting ensure ensuring provide
providing help helping drive driving manage managing maintain maintaining create creating write
writing environment environments solutions solution systems system business technical technology
technologies tools tool highly fast paced communication collaborate collaboration stakeholders
cross functional cross-functional cross-functionally problem problems solving w2 c2c c2h fte
data ai software application applications service services product products platform platforms
customer customers production professional research learning code stack industry industries
quickly want wants something anything everything people person someone look looks shape
status individual individuals unique latest listed committed intended meet meets multiple major
internal internally external practice practices scale travel turn prove real world
impact mission values culture join grow growth learn way ways thing things time make makes making
take takes get gets like around directly closely end high low large small big top key core deep
true open clear right next early late current future past language languages proficiency
priorities priority capability capabilities complexity operational consumer workflow workflows
international national global local market markets domain domains area areas kind type types
understand understands think thinking believe believes care cares bring brings works worked
ownership owns owner deploy deploying deployed ship shipping shipped launch launching
production-grade inclusive diverse diversity veteran disability gender race religion
usd u.s usa youtube linkedin github nbsp amp
""".split())  # noqa: SIM905

# Named whether they appear once or ten times. A post lists "Python, Spark,
# Airflow" exactly once, and counting alone would miss all three.
SKILLS = (
    "machine learning", "deep learning", "natural language processing", "computer vision",
    "data engineering", "data science", "data pipelines", "data modeling", "feature engineering",
    "model deployment", "model serving", "large language models", "generative ai",
    "prompt engineering", "fine-tuning", "retrieval augmented generation",
    "retrieval-augmented generation", "vector database", "vector store", "vector search",
    "knowledge graph", "distributed systems", "microservices", "rest api", "unit testing",
    "ci/cd", "a/b testing", "time series", "recommendation systems", "reinforcement learning",
    "federated learning", "experiment tracking", "model monitoring", "drift detection",
    "apache spark", "azure data factory", "azure synapse", "azure data lake", "azure devops",
    "hugging face", "aws glue", "azure openai", "azure ai search", "azure machine learning",
    "azure functions", "azure kubernetes service", "onnx runtime", "github actions",
    "vertex ai", "power bi", "azure monitor", "application insights", "semantic search",
    "python", "java", "scala", "golang", "rust", "typescript", "javascript", "sql", "nosql",
    "pytorch", "tensorflow", "keras", "scikit-learn", "xgboost", "lightgbm", "pandas", "numpy",
    "spark", "pyspark", "hadoop", "kafka", "airflow", "dbt", "flink", "databricks", "snowflake",
    "bigquery", "redshift", "postgres", "postgresql", "mysql", "mongodb", "redis", "dynamodb",
    "elasticsearch", "aws", "azure", "gcp", "sagemaker", "bedrock", "lambda", "s3", "ec2",
    "emr", "eks", "aks", "docker", "kubernetes", "terraform", "ansible", "jenkins", "git",
    "linux", "mlflow", "kubeflow", "mlops", "llmops", "llm", "llms", "rag", "nlp", "genai",
    "langchain", "langgraph", "llamaindex", "openai", "anthropic", "huggingface",
    "transformers", "bert", "gpt", "embeddings", "pinecone", "faiss", "weaviate", "chroma",
    "neo4j", "cypher", "vllm", "onnx", "dvc", "dataflow", "dataproc", "pub/sub", "spacy",
    "nltk", "streamlit", "informatica", "fastapi", "flask", "django", "react", "node.js",
    "graphql", "grpc", "etl", "elt", "tableau", "looker", "excel", "agile", "scrum", "jira",
    "statistics", "forecasting", "optimization", "agents", "agentic", "guardrails",
    "evaluation", "evals", "text2sql", "yolo", "cnn", "opencv", "ml", "gpu", "cuda", "api",
    "sdk",
)

# "Excel" the spreadsheet, not "you will excel at". The word must be written
# with its capital and must not be followed by the verb's usual next word.
# Nor "Excellent": without the letter guard after it, that word counted as
# Excel, and a post that said "Excellent" and never "Excel" raised KeyError
# when the list was sorted. Found by ranking 855 real roles by fit.
EXCEL_RE = re.compile(r"(?<![A-Za-z])Excel(?![A-Za-z])(?!\s+(?:in|at|as)\b)")
PLACEHOLDER_RE = re.compile(r"\[[^\]\n]{1,12}\]")

MAX_OTHER = 15      # repeated words and acronyms shown; skills are never cut
REPEATED_MIN = 3

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*[+#]*", re.IGNORECASE)

# A range is written with a hyphen, the word "to", or a long dash pasted from a web page.
_TO = r"\s?(?:-|–|—|to)\s?"
HOURLY_RE = re.compile(
    r"\$\s?\d{2,3}(?:\.\d\d)?(?:" + _TO + r"\$?\d{2,3}(?:\.\d\d)?)?\s*(?:/|per|an)\s*(?:hr|hour)\b"
    r"(?:\s+(?:on\s+)?(?:w2|c2c|1099))?", re.IGNORECASE)
SALARY_RE = re.compile(
    r"\$\s?\d{2,3}(?:,\d{3}|k)(?:" + _TO + r"\$?\d{2,3}(?:,\d{3}|k))?", re.IGNORECASE)
# One bounded gap before "months": two open-ended ones around an optional "+"
# made a digit followed by 40,000 spaces cost about n squared steps.
MONTHS_RE = re.compile(r"\d{1,2}(?:\s?(?:-|to)\s?\d{1,2})?\+?\s{0,3}months?\b", re.IGNORECASE)
# Ordered, and every one that matches is reported: "hybrid, 3 days onsite" is two facts.
MODES = (("remote", r"\bremote\b"), ("hybrid", r"\bhybrid\b"), ("on site", r"\bon-?\s?site\b"))
TERMS = (("W2", r"\bw-?2\b"), ("C2C", r"\bc2c\b|\bcorp[- ]to[- ]corp\b"), ("1099", r"\b1099\b"),
         ("contract to hire", r"\bcontract[- ]to[- ]hire\b|\bc2h\b"),
         ("full time", r"\bfull[- ]time\b|\bfte\b|\bpermanent\b"))


def _stem(tok: str) -> str:
    """Plural off, nothing cleverer: "pipelines" must find "pipeline".

    "this" and "status" are not plurals. Before the us/is guard the first real
    post returned the keywords "thi" and "statu".
    """
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith(("ss", "us", "is")):
        return tok[:-1]
    return tok


STOP_STEMS = STOP | frozenset(_stem(w) for w in STOP)


def _raw(text: str) -> list[str]:
    return TOKEN_RE.findall(text)


def _tokens(text: str) -> list[str]:
    return [_stem(t.lower()) for t in _raw(text)]


def _grams(toks: list[str], n: int) -> list[str]:
    return [" ".join(toks[i:i + n]) for i in range(len(toks) - n + 1)]


def _looks_technical(raw: str) -> bool:
    """SQL, S3, C++, PyTorch: an acronym, a digit, a symbol or an inner capital.

    Not a rate ("70-80/hr"), a requisition number ("CSQ427R171"), a sum of
    money ("200K") or two plain words joined by a slash ("and/or",
    "Seattle/Hybrid"): the slashed skills, such as CI/CD, are in SKILLS.
    """
    if (re.match(r"\d+[\-/.]", raw) or len(re.findall(r"\d", raw)) >= 4
            or re.fullmatch(r"\d+k\+?", raw, re.IGNORECASE) or "/" in raw):
        return False
    return (bool(re.search(r"[0-9+#/]", raw)) and bool(re.search(r"[a-zA-Z]", raw))
            or (raw.isupper() and 2 <= len(raw) <= 6)
            or bool(re.search(r"[a-z][A-Z]", raw)))


def keywords(job_text: str) -> list[dict[str, Any]]:
    """The words a screen would look for: skills first, then repeated words.

    `key` is what is matched (lower case, plural off); `word` is how the post
    first spelled it, which is the spelling to copy.
    """
    raw = _raw(job_text)
    toks = [_stem(t.lower()) for t in raw]
    count: dict[str, int] = {}
    first: dict[str, int] = {}
    surface: dict[str, str] = {}
    for n in (1, 2, 3, 4):
        for i, g in enumerate(_grams(toks, n)):
            count[g] = count.get(g, 0) + 1
            if g not in first:
                first[g] = i
                surface[g] = " ".join(raw[i:i + n])

    kind: dict[str, str] = {}
    for s in SKILLS:
        key = " ".join(_tokens(s))
        if key == "excel" and key in count:
            # Counted from the capitalised word alone, so the verb adds nothing.
            count[key] = len(EXCEL_RE.findall(job_text))
        if count.get(key):
            kind[key] = "skill"
    for r, key in zip(raw, toks, strict=True):
        if _looks_technical(r) and key not in STOP_STEMS and not key.isdigit():
            # All capitals and not a known skill: an abbreviation nobody here
            # can vouch for. S3 and PyTorch carry a digit or an inner capital.
            kind.setdefault(key, "acronym" if r.isalpha() and r.isupper() else "skill")
    for g, n in count.items():
        words = g.split(" ")
        if (n >= REPEATED_MIN and len(words) <= 2
                and not any(w in STOP_STEMS or w.isdigit() or len(w) < 3 for w in words)):
            kind.setdefault(g, "repeated")

    # "machine learning" said three times is one keyword, not also "machine"
    # three times and "learning" three times.
    for phrase in [k for k in kind if " " in k]:
        parts = phrase.split(" ")
        for sub in parts + _grams(parts, 2) + _grams(parts, 3):
            if sub != phrase and sub in kind and count[sub] <= count[phrase]:
                del kind[sub]

    # Every skill is returned. The list was cut at 40 once, skills included,
    # so a post naming 45 was scored out of 40 with five dropped unsaid.
    ranked = sorted(kind, key=lambda k: (kind[k] != "skill", -count[k], first[k]))
    skills = [k for k in ranked if kind[k] == "skill"]
    other = [k for k in ranked if kind[k] != "skill"][:MAX_OTHER]
    return [{"key": k, "word": surface[k], "count": count[k], "kind": kind[k]}
            for k in skills + other]


def facts(text: str) -> list[dict[str, str]]:
    """What a recruiter's message states outright, with the line it came from."""
    out: list[dict[str, str]] = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    def add(label: str, value: str, line: str) -> None:
        out.append({"label": label, "value": value, "line": line[:200]})

    for label, rx in (("Hourly rate", HOURLY_RE), ("Salary", SALARY_RE), ("Length", MONTHS_RE)):
        for ln in lines:
            # An hourly figure is not also a salary: "$75/hr" must not be read twice.
            m = rx.search(HOURLY_RE.sub("", ln) if rx is SALARY_RE else ln)
            if m:
                add(label, m.group(0).strip(), ln)
                break
    for label, table in (("Where", MODES), ("Terms", TERMS)):
        hit = [(name, ln) for name, rx in table
               for ln in lines if re.search(rx, ln, re.IGNORECASE)]
        seen = list(dict.fromkeys(name for name, _ in hit))
        if seen:
            add(label, ", ".join(seen), hit[0][1])
    return out


def match(resume_text: str, job_text: str) -> dict[str, Any]:
    """Each keyword, and whether the resume has the word. Skills alone are scored."""
    toks = _tokens(resume_text)
    have = set(toks) | set(_grams(toks, 2)) | set(_grams(toks, 3)) | set(_grams(toks, 4))
    words = [{"word": k["word"], "count": k["count"], "kind": k["kind"],
              "found": k["key"] in have
              # The resume's "we excel" is not the spreadsheet either.
              and (k["key"] != "excel" or bool(EXCEL_RE.search(resume_text)))}
             for k in keywords(job_text)]
    skills = [w for w in words if w["kind"] == "skill"]
    found = sum(1 for w in skills if w["found"])
    return {"keywords": words, "found": found, "total": len(skills),
            "percent": round(100 * found / len(skills)) if skills else 0,
            "facts": facts(job_text),
            # "[X]%" left in a resume is read by a screen as the letter X.
            "resume_placeholders": PLACEHOLDER_RE.findall(resume_text)[:20]}


DEMO_JOB = """Senior ML Engineer, 6+ months contract, hybrid (3 days on-site in Chicago).
Rate: $70-80/hr on W2. Req CSQ427R171. This status matters. This status is this status.
We need strong Python and PyTorch. You will build data pipelines in Spark and Airflow.
Experience with machine learning in production. Machine learning models served on AWS (S3).
Data pipelines must be tested. CI/CD and C++ are a plus. 5+ years of experience.
Insurance claims, insurance pricing and insurance fraud. Work quickly, quickly, quickly."""
DEMO_RESUME = ("Built a data pipeline in Python and Spark on AWS S3. PyTorch models. "
               "CI/CD with Jenkins.")


def _demo() -> None:
    r = match(DEMO_RESUME, DEMO_JOB)
    by = {k["word"].lower(): k for k in r["keywords"]}
    found = {w: k["found"] for w, k in by.items()}
    for w in ("python", "pytorch", "spark", "s3", "ci/cd"):
        assert found[w], (w, found)
    assert found["data pipelines"] is True, found   # plural in the post, singular in the resume
    for w in ("machine learning", "airflow", "c++"):
        assert found[w] is False, (w, found)
    assert "machine" not in by and "learning" not in by, by      # folded into the phrase
    assert "experience" not in by and "5" not in by, by
    assert "70-80/hr" not in by and "w2" not in by, by           # a rate is a fact, not a skill
    assert "csq427r171" not in by, by                            # nor is a requisition number
    assert [k["word"] for k in keywords("Seattle/Hybrid and/or $200K, CI/CD")] == ["CI/CD"]
    assert not {"thi", "statu", "this", "status", "quickly"} & set(by), by
    assert by["insurance"]["kind"] == "repeated", by             # shown, never scored
    kinds = {k["word"]: k["kind"] for k in keywords("We excel at speed. The FDE team uses SQL.")}
    assert kinds == {"SQL": "skill", "FDE": "acronym"}, kinds
    assert [k["word"] for k in keywords("Advanced Excel and Excel macros")] == ["Excel"]
    assert keywords("Excel is needed. You will excel at it.")[0]["count"] == 1
    assert keywords("Excellent communication. Python.") == keywords("Great communication. Python.")
    assert match("We excel at SQL", "Excel and SQL")["found"] == 1
    assert match("Cut latency [X]% on [N] nodes", "Python")["resume_placeholders"] == ["[X]", "[N]"]
    skills = [k for k in r["keywords"] if k["kind"] == "skill"]
    assert r["total"] == len(skills) and r["found"] == sum(k["found"] for k in skills)
    f = {x["label"]: x["value"] for x in r["facts"]}
    assert f["Hourly rate"].lower().startswith("$70-80/hr"), f
    assert "Salary" not in f, f
    assert f["Length"] == "6+ months" and f["Where"] == "hybrid, on site" and f["Terms"] == "W2", f
    assert facts("Pay: $182,000—$250,000 USD")[0]["value"] == "$182,000—$250,000"
    # The same text twice gives the same order: nothing here iterates a set.
    assert keywords(DEMO_JOB) == keywords(DEMO_JOB)
    assert match("", "hello there")["total"] == 0
    assert match("", ", ".join(SKILLS[:60]))["total"] >= 55            # no cut at 40
    assert facts("6 - 12 months")[0]["value"] == "6 - 12 months"
    assert not MONTHS_RE.search("1" + " " * 40_000 + "x")              # and it returns at once
    print(f"ats self-check ok: {r['found']} of {r['total']} skills found: "
          + ", ".join(("+" if k["found"] else "-") + k["word"] for k in r["keywords"]))


if __name__ == "__main__":
    _demo()
