"""The resume keyword check: words found, words missing, and nothing invented."""

import pytest
from fastapi.testclient import TestClient

from staffing import ats
from staffing.api import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "t.db"), raise_server_exceptions=False) as c:
        yield c


def test_the_matcher_passes_its_own_self_check():
    ats._demo()


def test_a_check_with_no_saved_resume_is_refused_not_scored_zero(client):
    """0% would read as "your resume matches nothing"; the truth is that
    there is no resume to read."""
    r = client.post("/api/resume/match", json={"job_text": ats.DEMO_JOB})
    assert r.status_code == 400 and "resume" in r.json()["detail"]


def test_missing_keywords_are_named_and_the_resume_is_not_changed(client):
    client.put("/api/profile", json={"resume_text": ats.DEMO_RESUME})
    assert client.post("/api/resume/match", json={"job_text": " "}).status_code == 400
    r = client.post("/api/resume/match", json={"job_text": ats.DEMO_JOB}).json()
    missing = [k["word"].lower() for k in r["keywords"] if not k["found"]]
    assert "airflow" in missing and "machine learning" in missing and "python" not in missing
    assert r["found"] <= r["total"] and 0 < r["percent"] < 100
    assert {"Hourly rate", "Length", "Where", "Terms"} <= {f["label"] for f in r["facts"]}
    assert client.get("/api/profile").json()["resume_text"] == ats.DEMO_RESUME


def test_resume_text_is_not_one_of_the_eight_materials(client):
    """The checklist is what a recruiter asks for. Pasted text is a tool."""
    p = client.put("/api/profile", json={"resume_text": "x", "rate": "$80/hr"}).json()
    assert len(p["checklist"]) == 8
    assert "where you can work" in p["gaps"]        # the first message reads it
    assert [s["label"] for s in p["checklist"] if not s["done"]] == p["gaps"]
    assert next(s for s in p["checklist"] if s["field"] == "rate")["done"] is True


def test_only_skills_are_scored_and_repeated_words_are_shown_apart(client):
    """Three real posts on 2026-12-12 put "quickly" and "benefit" in the score."""
    client.put("/api/profile", json={"resume_text": ats.DEMO_RESUME})
    r = client.post("/api/resume/match", json={"job_text": ats.DEMO_JOB}).json()
    kinds = {k["word"].lower(): k["kind"] for k in r["keywords"]}
    assert kinds["insurance"] == "repeated" and kinds["python"] == "skill"
    assert r["total"] == sum(1 for k in r["keywords"] if k["kind"] == "skill")


def test_a_checked_post_is_kept_once_and_can_be_read_back(client):
    client.put("/api/profile", json={"resume_text": ats.DEMO_RESUME})
    for _ in range(2):
        client.post("/api/resume/match", json={"job_text": ats.DEMO_JOB})
    posts = client.get("/api/resume/posts").json()
    assert len(posts) == 1 and posts[0]["title"].startswith("Senior ML Engineer")
    assert client.get(f"/api/resume/posts/{posts[0]['id']}").json()["text"] == ats.DEMO_JOB
    assert client.get("/api/resume/posts/999").status_code == 404


def test_the_resume_file_is_read_and_an_unknown_type_is_refused(client, tmp_path):
    import zipfile

    assert client.post("/api/resume/read-file").status_code == 400       # no path yet
    docx = tmp_path / "r.docx"
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("word/document.xml",
                   f'<w:document xmlns:w="{w}"><w:body><w:p><w:r><w:t>Python and '
                   f'</w:t></w:r><w:r><w:t>Spark</w:t></w:r></w:p><w:p><w:r><w:t>Azure'
                   f'</w:t></w:r></w:p></w:body></w:document>')
    client.put("/api/profile", json={"resume_path": str(docx)})
    assert client.post("/api/resume/read-file").json()["text"] == "Python and Spark\nAzure"
    # reading is not saving
    assert client.get("/api/profile").json()["resume_text"] == ""

    for name, why in (("r.exe", "must end in"), ("gone.txt", "no file"), ("empty.txt", "no text")):
        if name == "empty.txt":
            (tmp_path / name).write_text("  ")
        client.put("/api/profile", json={"resume_path": str(tmp_path / name)})
        r = client.post("/api/resume/read-file")
        assert r.status_code == 400 and why in r.json()["detail"], r.json()


def test_a_resume_with_a_bracket_left_in_it_is_not_ready(client):
    """"A tailored resume: done" showed beside a resume that still said [X]%."""
    p = client.put("/api/profile", json={"resume_path": "r.pdf", "resume_text": "ok"}).json()
    assert next(s for s in p["checklist"] if s["field"] == "resume_path")["done"] is True
    p = client.put("/api/profile", json={"resume_text": "Cut latency [X]%."}).json()
    step = next(s for s in p["checklist"] if s["field"] == "resume_path")
    assert step["done"] is False and "[X]" in step["label"] and step["label"] in p["gaps"]
    # the same count wherever it is asked for
    assert client.get("/api/profile").json()["gaps"] == p["gaps"]


def test_unfilled_placeholders_in_the_resume_are_reported(client):
    client.put("/api/profile", json={"resume_text": "Python. Cut latency by [X]%."})
    r = client.post("/api/resume/match", json={"job_text": "Python and SQL"}).json()
    assert r["resume_placeholders"] == ["[X]"]


def test_a_docx_that_inflates_or_cannot_be_opened_is_a_sentence_not_a_500(client, tmp_path):
    import zipfile

    from staffing import resumefile
    bomb = tmp_path / "bomb.docx"
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (resumefile.MAX_INFLATED + 1))
    assert bomb.stat().st_size < resumefile.MAX_BYTES
    notzip = tmp_path / "plain.docx"
    notzip.write_text("not a zip")
    for f, why in ((bomb, "too large inside"), (notzip, "not a readable")):
        client.put("/api/profile", json={"resume_path": str(f)})
        r = client.post("/api/resume/read-file")
        assert r.status_code == 400 and why in r.json()["detail"], r.json()


def test_an_oversized_paste_is_refused(client):
    assert client.put("/api/profile", json={"resume_text": "x" * 40_001}).status_code == 400


# --- wording from the local model -------------------------------------------------

RESUME = ("Built ETL jobs in Airflow that load 40 tables a night.\n"
          "Trained PyTorch models for search ranking.")
POST = "Requirements: PyTorch, Kubernetes, data pipelines, Airflow."


def _model(monkeypatch, answer):
    from staffing import tailor
    monkeypatch.setattr(tailor, "status", lambda: {"configured": True, "model": "test-model",
                                                   "detail": ""})
    sent = []
    monkeypatch.setattr(tailor, "_chat", lambda model, prompt: sent.append(prompt) or answer)
    return sent


def test_a_suggestion_that_quotes_no_line_of_the_resume_is_left_out(client, monkeypatch):
    import json
    client.put("/api/profile", json={"resume_text": RESUME})
    sent = _model(monkeypatch, json.dumps({"suggestions": [
        {"line": "Built ETL jobs in Airflow that load 40 tables a night.",
         "rewrite": "Built data pipelines in Airflow that load 40 tables a night.",
         "skill": "data pipelines"},
        {"line": "Ran Kubernetes clusters for 3 years.", "rewrite": "Ran Kubernetes.",
         "skill": "Kubernetes"}]}))
    got = client.post("/api/resume/suggest", json={"job_text": POST}).json()
    assert [(s["skill"], s["adds"]) for s in got["suggestions"]] == [("data pipelines", [])]
    assert got["dropped"] == 1 and got["model"] == "test-model"
    # The resume and the missing skills go to the model; the job post does not.
    assert "Airflow that load 40 tables" in sent[0] and "Kubernetes" in sent[0]
    assert "Requirements:" not in sent[0]
    # And nothing was written: the resume is as it was.
    assert client.get("/api/profile").json()["resume_text"] == RESUME


def test_what_a_rewrite_adds_beyond_its_skill_is_flagged_not_hidden(client, monkeypatch):
    import json
    client.put("/api/profile", json={"resume_text": RESUME})
    _model(monkeypatch, json.dumps({"suggestions": [
        {"line": "Trained PyTorch models for search ranking.",
         "rewrite": "Trained PyTorch models on Kubernetes with Docker, raising clicks 30%.",
         "skill": "Kubernetes"}]}))
    got = client.post("/api/resume/suggest", json={"job_text": POST}).json()
    assert got["suggestions"][0]["adds"] == ["Docker", "30"]


def test_a_model_that_does_not_answer_in_json_is_an_error_never_a_suggestion(client, monkeypatch):
    client.put("/api/profile", json={"resume_text": RESUME})
    _model(monkeypatch, "Sure! Here are some ideas for your resume.")
    assert client.post("/api/resume/suggest", json={"job_text": POST}).status_code == 502


def test_with_no_model_it_is_a_503_and_with_nothing_missing_no_model_is_asked(client, monkeypatch):
    from staffing import tailor
    client.put("/api/profile", json={"resume_text": RESUME})
    monkeypatch.setattr(tailor, "status", lambda: {"configured": False, "model": "",
                                                   "detail": "no local model server"})
    r = client.post("/api/resume/suggest", json={"job_text": POST})
    assert r.status_code == 503 and "no local model" in r.json()["detail"]
    done = client.post("/api/resume/suggest", json={"job_text": "Requirements: PyTorch, Airflow."})
    assert done.status_code == 200 and done.json()["suggestions"] == []
    assert client.post("/api/resume/suggest", json={"job_text": " "}).status_code == 400


def test_the_wording_check_passes_its_own_self_check(monkeypatch):
    from staffing import tailor
    monkeypatch.setattr(tailor, "status", lambda: {"configured": False, "detail": "none"})
    tailor._demo()

