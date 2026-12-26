"""API tests with the agent mocked out (no API key, no LLM)."""
import pytest
from fastapi.testclient import TestClient

import api.main as main


@pytest.fixture
def client(tmp_path, monkeypatch, tiny_db):
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(main, "DEFAULT_DB_PATH", tiny_db)
    main._history.clear()
    calls = []

    def fake_ask(question, db_path):
        calls.append((question, db_path))
        return {"status": "ok", "answer_rows": [{"n": 1}], "columns": ["n"],
                "chart_spec": {"type": "number", "figure": None}, "explanation": "One. Done.",
                "sql": "SELECT 1 AS n\nLIMIT 1000", "retries": 0, "latency_s": 0.01, "message": ""}

    monkeypatch.setattr(main, "ask", fake_ask)
    c = TestClient(main.app)
    c.calls = calls
    return c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_ask_default_db(client, tiny_db):
    r = client.post("/ask", json={"question": "How many?"})
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert client.calls[0] == ("How many?", tiny_db)


def test_upload_then_ask(client):
    r = client.post("/upload", files={"file": ("sales.csv", b"city,revenue\nLahore,10\n", "text/csv")})
    assert r.status_code == 200
    body = r.json()
    assert body["tables"] == ["sales"]
    r2 = client.post("/ask", json={"question": "Total?", "db_id": body["db_id"]})
    assert r2.status_code == 200
    assert client.calls[-1][1].endswith(f"{body['db_id']}.db")


def test_upload_rejects_bad_type(client):
    r = client.post("/upload", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 400


def test_bad_db_id_rejected(client):
    assert client.post("/ask", json={"question": "x", "db_id": "../../etc/passwd"}).status_code == 400
    assert client.post("/ask", json={"question": "x", "db_id": "0" * 32}).status_code == 404


def test_empty_question_rejected(client):
    assert client.post("/ask", json={"question": ""}).status_code == 422


def test_history(client):
    client.post("/ask", json={"question": "first"})
    client.post("/ask", json={"question": "second"})
    h = client.get("/history").json()
    assert [x["question"] for x in h] == ["second", "first"]
    assert h[0]["status"] == "ok" and "latency_s" in h[0]
