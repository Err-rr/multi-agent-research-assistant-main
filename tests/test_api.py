"""/ask guards and responses, with the agent pipeline mocked (no LLM calls)."""
import pytest
from fastapi.testclient import TestClient

import src.main as main

ANSWER = {
    "question": "q",
    "answer": "Attention is ... [Paper [p.3]]",
    "route": "CORPUS",
    "review_verdict": "PASS",
    "verified": True,
    "retrieved_context": [],
    "metrics": {"route": "CORPUS"},
}


calls = []  # what /ask passed to the (mocked) pipeline


@pytest.fixture
def client(monkeypatch):
    calls.clear()

    async def fake_run_query(question, history=None):
        calls.append({"question": question, "history": history})
        return {**ANSWER, "question": question}

    monkeypatch.setattr(main, "run_query", fake_run_query)
    monkeypatch.setattr(main, "API_KEY", "")
    monkeypatch.setattr(main, "RATE_LIMIT_PER_MIN", 10)
    main._recent_calls.clear()
    yield TestClient(main.app)
    main._recent_calls.clear()


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_ask_returns_answer_without_internal_fields(client):
    r = client.post("/ask", json={"question": "What is attention?"})
    assert r.status_code == 200
    body = r.json()
    assert body["question"] == "What is attention?"
    assert body["verified"] is True and body["route"] == "CORPUS"
    assert "retrieved_context" not in body  # response_model drops eval-only data


def test_unverified_answer_is_flagged(client, monkeypatch):
    async def failing_review(question, history=None):
        return {**ANSWER, "review_verdict": "FAIL: claim 2 ungrounded", "verified": False}

    monkeypatch.setattr(main, "run_query", failing_review)
    assert client.post("/ask", json={"question": "q"}).json()["verified"] is False


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong"}])
def test_api_key_required_when_set(client, monkeypatch, headers):
    monkeypatch.setattr(main, "API_KEY", "secret")
    r = client.post("/ask", json={"question": "q"}, headers=headers)
    assert r.status_code == 401


def test_correct_api_key_is_accepted(client, monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "secret")
    r = client.post("/ask", json={"question": "q"}, headers={"X-API-Key": "secret"})
    assert r.status_code == 200


@pytest.mark.parametrize("question", ["", "x" * (main.MAX_QUESTION_CHARS + 1)])
def test_question_length_is_validated(client, question):
    assert client.post("/ask", json={"question": question}).status_code == 422


def test_max_length_question_is_allowed(client):
    q = "x" * main.MAX_QUESTION_CHARS
    assert client.post("/ask", json={"question": q}).status_code == 200


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(main, "RATE_LIMIT_PER_MIN", 3)
    codes = [client.post("/ask", json={"question": "q"}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_pipeline_failure_returns_503(client, monkeypatch):
    async def boom(question, history=None):
        raise RuntimeError("Vertex unreachable")

    monkeypatch.setattr(main, "run_query", boom)
    r = client.post("/ask", json={"question": "q"})
    assert r.status_code == 503
    assert "Vertex" not in r.text  # internal error details are not leaked


def test_history_defaults_to_empty(client):
    client.post("/ask", json={"question": "What is LoRA?"})
    assert calls == [{"question": "What is LoRA?", "history": []}]


def test_history_is_passed_to_the_pipeline(client):
    history = [{"question": "What is LoRA?", "answer": "Low-rank adapters."}]
    r = client.post("/ask", json={"question": "Explain more", "history": history})
    assert r.status_code == 200
    assert calls == [{"question": "Explain more", "history": history}]


def test_too_many_history_turns_is_rejected(client):
    history = [{"question": "q", "answer": "a"}] * (main.MAX_HISTORY_TURNS + 1)
    assert client.post("/ask", json={"question": "q", "history": history}).status_code == 422
    assert calls == []


@pytest.mark.parametrize(
    "turn",
    [
        {"question": "x" * (main.MAX_QUESTION_CHARS + 1), "answer": "a"},
        {"question": "q", "answer": "x" * (main.MAX_ANSWER_CHARS + 1)},
        {"question": "q"},
    ],
)
def test_invalid_history_turn_is_rejected(client, turn):
    assert client.post("/ask", json={"question": "q", "history": [turn]}).status_code == 422
