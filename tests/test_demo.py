"""The public demo: off unless asked, its hostnames only, and no route past its own data."""

import pytest
from fastapi.testclient import TestClient

from staffing import demo
from staffing.api import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(demo.build(tmp_path / "d.db"))) as c:
        yield c


def test_a_public_hostname_is_refused_when_the_demo_is_off(client, monkeypatch):
    monkeypatch.delenv("STAFFING_DEMO", raising=False)
    monkeypatch.setenv("STAFFING_PUBLIC_HOSTS", "*.trycloudflare.com")
    r = client.get("/api/companies", headers={"Host": "fox.trycloudflare.com"})
    assert r.status_code == 403


def test_the_demo_answers_its_hostname_and_no_other(client, monkeypatch):
    monkeypatch.setenv("STAFFING_DEMO", "1")
    monkeypatch.setenv("STAFFING_PUBLIC_HOSTS", "*.trycloudflare.com")
    ok = client.get("/api/companies", headers={"Host": "fox.trycloudflare.com"})
    assert ok.status_code == 200 and len(ok.json()) > 0
    assert client.get("/api/companies", headers={"Host": "evil.example"}).status_code == 403


def test_the_demo_refuses_files_the_web_the_model_and_uploads(client, monkeypatch):
    monkeypatch.setenv("STAFFING_DEMO", "1")
    for method, path in (("POST", "/api/resume/read-file"), ("POST", "/api/import"),
                         ("GET", "/api/companies/1/news"), ("POST", "/api/linkedin/archive"),
                         ("POST", "/api/roles/refresh/1"), ("POST", "/api/backup")):
        assert client.request(method, path, json={}).status_code == 403, path
    assert client.get("/api/today").status_code == 200


def test_the_demo_never_reads_the_owners_crm_import_or_private_docs(client, monkeypatch, tmp_path):
    from staffing import crm

    real = tmp_path / "crm-import.db"
    real.write_bytes(b"not empty")
    monkeypatch.setattr(crm, "CRM_DB_PATH", real)
    monkeypatch.setenv("STAFFING_DEMO", "1")
    assert crm._path(None) != real and not crm._path(None).exists()
    paths = [d["path"] for d in client.get("/api/library").json()["docs"]]
    assert "README.md" in paths
    assert not [p for p in paths if p.startswith("docs/") or p in ("STATUS.md", "CLAUDE.md")]
    assert client.get("/api/library/handbook").status_code == 403
