"""Streamlit UI sends recent turns with each question (requests.post mocked)."""
import pytest
import requests
from streamlit.testing.v1 import AppTest

sent = []  # JSON bodies the UI posted to /ask


class FakeResponse:
    def __init__(self, question, fail=False):
        self.question, self.fail = question, fail
        self.status_code = 500 if fail else 200
        self.text = "boom"

    def raise_for_status(self):
        if self.fail:
            raise requests.exceptions.HTTPError(response=self)

    def json(self):
        return {"question": self.question, "answer": f"answer to {self.question}",
                "route": "CORPUS", "review_verdict": "PASS", "verified": True, "metrics": {}}


@pytest.fixture
def app(monkeypatch):
    sent.clear()

    def fake_post(url, json, headers, timeout):
        sent.append(json)
        return FakeResponse(json["question"], fail=json["question"].startswith("FAIL"))

    monkeypatch.setattr(requests, "post", fake_post)
    at = AppTest.from_file("ui/app_streamlit.py", default_timeout=30)
    at.run()
    return at


def ask(at, question):
    at.chat_input[0].set_value(question).run()
    assert not at.exception


def test_first_question_sends_empty_history(app):
    ask(app, "What is LoRA?")
    assert sent == [{"question": "What is LoRA?", "history": []}]


def test_follow_up_sends_previous_turn(app):
    ask(app, "What is LoRA?")
    ask(app, "Explain more")
    assert sent[1] == {
        "question": "Explain more",
        "history": [{"question": "What is LoRA?", "answer": "answer to What is LoRA?"}],
    }


def test_error_turns_are_not_sent(app):
    ask(app, "What is LoRA?")
    ask(app, "FAIL this one")
    ask(app, "Explain more")
    assert sent[2]["history"] == [{"question": "What is LoRA?", "answer": "answer to What is LoRA?"}]


def test_only_last_three_turns_are_sent(app):
    for i in range(5):
        ask(app, f"q{i}")
    assert [t["question"] for t in sent[4]["history"]] == ["q1", "q2", "q3"]


def test_clear_chat_resets_history(app):
    ask(app, "What is LoRA?")
    app.sidebar.button[0].click().run()
    ask(app, "New topic")
    assert sent[1]["history"] == []
