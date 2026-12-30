import io
import os
import sys
import tempfile
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from reportlab.pdfgen import canvas

TMP = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", f"sqlite:///{TMP}/test.db")  # never touch real data
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-123"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main  # noqa: E402
import rag  # noqa: E402
from db import Base, Chunk, engine  # noqa: E402


class FakeModels:
    """Stands in for Gemini, so tests are free and offline."""
    broken = False

    def embed_content(self, model, contents, config):
        if self.broken:
            raise RuntimeError("model down")
        return types.SimpleNamespace(
            embeddings=[types.SimpleNamespace(values=[1.0, 0.5]) for _ in contents])

    def generate_content(self, **kwargs):
        return types.SimpleNamespace(text="stub [1]")


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    rag._client = types.SimpleNamespace(models=FakeModels())
    with TestClient(main.app) as c:
        yield c


def login(client, name):
    client.post("/signup", json={"username": name, "password": "password123"})
    r = client.post("/login", data={"username": name, "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def pdf(text):
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 700, text)
    c.save()
    return buf.getvalue()


def upload(client, headers, data, name="a.pdf"):
    return client.post("/documents", headers=headers, files={"file": (name, data)})


def test_login_required(client):
    assert client.get("/documents").status_code == 401
    assert client.post("/ask", json={"question": "hi"}).status_code == 401


def test_wrong_password(client):
    login(client, "asha")
    r = client.post("/login", data={"username": "asha", "password": "nope-nope"})
    assert r.status_code == 401


def test_upload_and_ask(client):
    h = login(client, "asha")
    assert upload(client, h, pdf("Leave is 20 days")).status_code == 201
    r = client.post("/ask", headers=h, json={"question": "leave?"}).json()
    assert r["sources"][0]["page"] == 1


def test_users_cannot_see_each_others_files(client):
    a, b = login(client, "asha"), login(client, "ravi")
    doc_id = upload(client, a, pdf("Asha secret")).json()["id"]
    assert client.get("/documents", headers=b).json() == []
    assert client.post("/ask", headers=b, json={"question": "secret?"}).json()["sources"] == []
    assert client.delete(f"/documents/{doc_id}", headers=b).status_code == 404
    assert client.delete(f"/documents/{doc_id}", headers=a).status_code == 204


@pytest.mark.parametrize("data", [b"hello", b"%PDF-1.4 broken"])
def test_bad_files(client, data):
    assert upload(client, login(client, "asha"), data).status_code == 400


def test_model_failure_saves_nothing(client):
    h = login(client, "asha")
    rag._client.models.broken = True
    assert upload(client, h, pdf("x y z")).status_code == 502
    assert client.get("/documents", headers=h).json() == []


def test_backup_model_used_when_main_is_busy(client):
    tried = []

    def busy_then_ok(model, **kwargs):
        tried.append(model)
        if model == rag.CHAT_MODEL:
            raise rag.errors.ServerError(503, {"error": {"message": "busy"}})
        return types.SimpleNamespace(text="from backup")

    h = login(client, "asha")
    upload(client, h, pdf("Leave is 20 days"))
    rag._client.models.generate_content = busy_then_ok
    r = client.post("/ask", headers=h, json={"question": "leave?"})
    assert r.json()["answer"] == "from backup" and len(tried) == 2


def test_ui_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Ask My Company Data" in r.text
    assert client.get("/static/app.js").status_code == 200


def test_small_library_is_read_in_full_and_only_cited_pages_return(client):
    h = login(client, "asha")
    for i in range(8):
        upload(client, h, pdf(f"Place number {i}"), f"{i}.pdf")
    seen = []

    def cite_last(model, contents, config):
        seen.append(contents)
        return types.SimpleNamespace(text="Found it [8].")

    rag._client.models.generate_content = cite_last
    r = client.post("/ask", headers=h, json={"question": "list places"}).json()
    assert all(f"Place number {i}" in seen[0] for i in range(8))
    assert r["answer"] == "Found it [1]."
    assert [s["source"] for s in r["sources"]] == ["7.pdf"]


def test_list_after_heading_gets_blank_line():
    text = "**Religious**\n1. A\n2. B\n**Historical**\n14. C\n15. D"
    fixed = rag.fix_lists(text)
    assert "**Historical**\n\n14. C\n15. D" in fixed and "1. A\n2. B" in fixed


def test_search_ranks_by_similarity_and_delete_removes_chunks(client):
    def by_word(model, contents, config):
        return types.SimpleNamespace(embeddings=[types.SimpleNamespace(
            values=[float("leave" in c), float("salary" in c), 0.1]) for c in contents])

    rag._client.models.embed_content = by_word
    h = login(client, "asha")
    upload(client, h, pdf("leave policy"), "leave.pdf")
    doc_id = upload(client, h, pdf("salary policy"), "pay.pdf").json()["id"]
    with Session(engine) as db:
        assert rag.retrieve(db, 1, "salary?", k=1)[0]["source"] == "pay.pdf"
    client.delete(f"/documents/{doc_id}", headers=h)
    with Session(engine) as db:
        assert [c.source for c in db.scalars(select(Chunk))] == ["leave.pdf"]


def test_daily_limits(client, monkeypatch):
    monkeypatch.setitem(main.LIMITS, "ask", (2, 3))
    a, b = login(client, "asha"), login(client, "ravi")

    def ask(headers):
        return client.post("/ask", headers=headers, json={"question": "hi"}).status_code

    assert [ask(a), ask(a), ask(a)] == [200, 200, 429]  # per user
    assert [ask(b), ask(b)] == [200, 429]  # everyone together
