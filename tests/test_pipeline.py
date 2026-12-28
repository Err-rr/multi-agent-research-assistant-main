"""Follow-up context: build_prompt, and that run_query sends it to the model."""
import asyncio
from typing import AsyncGenerator

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.genai import types

import src.pipeline as pipeline
from src.config import DRAFT_ANSWER
from src.pipeline import MAX_HISTORY_ANSWER_CHARS, MAX_HISTORY_TURNS, build_prompt


def test_no_history_leaves_question_unchanged():
    assert build_prompt("What is LoRA?") == "What is LoRA?"
    assert build_prompt("What is LoRA?", []) == "What is LoRA?"


def test_history_is_prefixed_as_context():
    prompt = build_prompt(
        "Explain more", [{"question": "What is LoRA?", "answer": "Low-rank adapters [LoRA [p.1]]"}]
    )
    assert prompt.endswith("Current question: Explain more")
    assert "Q: What is LoRA?\nA: Low-rank adapters [LoRA [p.1]]" in prompt
    assert "NOT evidence" in prompt


def test_only_the_most_recent_turns_are_kept():
    history = [{"question": f"q{i}", "answer": f"a{i}"} for i in range(MAX_HISTORY_TURNS + 2)]
    prompt = build_prompt("now", history)
    kept = [f"q{i}" for i in range(2, MAX_HISTORY_TURNS + 2)]
    assert all(f"Q: {q}\n" in prompt for q in kept)
    assert "Q: q0\n" not in prompt and "Q: q1\n" not in prompt


def test_long_answers_are_truncated():
    prompt = build_prompt("more", [{"question": "q", "answer": "x" * (MAX_HISTORY_ANSWER_CHARS + 500)}])
    assert "x" * MAX_HISTORY_ANSWER_CHARS + " [...]" in prompt
    assert "x" * (MAX_HISTORY_ANSWER_CHARS + 1) not in prompt


def test_incomplete_turns_are_skipped():
    assert build_prompt("q", [{"question": "earlier", "answer": ""}, {"answer": "a"}]) == "q"


class RecordingLlm(BaseLlm):
    """Fake model: records the user text it receives and answers once."""

    seen: list = []

    async def generate_content_async(self, llm_request, stream=False) -> AsyncGenerator[LlmResponse, None]:
        RecordingLlm.seen.append(
            "\n".join(p.text for c in llm_request.contents for p in (c.parts or []) if p.text)
        )
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="draft")]))


def test_run_query_sends_history_to_the_model(monkeypatch):
    RecordingLlm.seen = []
    agent = LlmAgent(name="A", model=RecordingLlm(model="fake"), instruction="x", output_key=DRAFT_ANSWER)
    monkeypatch.setattr(pipeline, "root_agent", agent)
    history = [{"question": "What is LoRA?", "answer": "Low-rank adapters."}]

    result = asyncio.run(pipeline.run_query("Explain more", history=history))

    assert result["question"] == "Explain more"
    assert result["answer"] == "draft"
    assert "Q: What is LoRA?" in RecordingLlm.seen[0]
    assert "Current question: Explain more" in RecordingLlm.seen[0]


def test_run_query_without_history_sends_plain_question(monkeypatch):
    RecordingLlm.seen = []
    agent = LlmAgent(name="A", model=RecordingLlm(model="fake"), instruction="x", output_key=DRAFT_ANSWER)
    monkeypatch.setattr(pipeline, "root_agent", agent)
    asyncio.run(pipeline.run_query("What is LoRA?"))
    assert RecordingLlm.seen[0] == "What is LoRA?"
