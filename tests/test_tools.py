"""rag_search / web_search: results, evidence saved for the Reviewer, error results."""
import asyncio
import inspect
from types import SimpleNamespace

import pytest

import src.tools.rag_search as rag
import src.tools.web_search as web


def _ctx():
    return SimpleNamespace(state={})


def test_tools_are_async():
    # ADK runs sync tools on the event loop; async tools keep other requests responsive.
    assert inspect.iscoroutinefunction(rag.rag_search)
    assert inspect.iscoroutinefunction(web.web_search)


def test_rag_search_returns_hits_and_saves_evidence(monkeypatch):
    hits = [{"title": "Attention Is All You Need", "page": 3, "text": "Scaled dot-product", "score": 0.91234}]
    monkeypatch.setattr(rag, "retrieve", lambda query, k: hits)
    ctx = _ctx()
    result = asyncio.run(rag.rag_search("attention", ctx))
    assert result == {
        "source": "corpus",
        "results": [{"citation": "Attention Is All You Need [p.3]", "text": "Scaled dot-product", "score": 0.912}],
    }
    assert ctx.state["retrieved_context"] == [
        {"origin": "corpus", "citation": "Attention Is All You Need [p.3]", "text": "Scaled dot-product"}
    ]


def test_rag_search_appends_to_existing_evidence(monkeypatch):
    monkeypatch.setattr(rag, "retrieve", lambda query, k: [{"title": "T", "page": 1, "text": "x", "score": 0.5}])
    ctx = _ctx()
    ctx.state["retrieved_context"] = [{"origin": "web", "citation": "https://a.test", "text": "y"}]
    asyncio.run(rag.rag_search("q", ctx))
    assert [e["origin"] for e in ctx.state["retrieved_context"]] == ["web", "corpus"]


def test_rag_search_error_result(monkeypatch):
    def missing_index(query, k):
        raise FileNotFoundError("faiss_index/corpus.faiss")

    monkeypatch.setattr(rag, "retrieve", missing_index)
    ctx = _ctx()
    result = asyncio.run(rag.rag_search("q", ctx))
    assert result == {"source": "corpus", "error": "Corpus search is unavailable.", "results": []}
    assert ctx.state == {}


class FakeTavily:
    calls = []

    def __init__(self, api_key):
        self.api_key = api_key

    def search(self, query, **kwargs):
        FakeTavily.calls.append((self.api_key, query, kwargs))
        return {"answer": "A", "results": [{"title": "T", "url": "https://u.test", "content": "C"}]}


@pytest.fixture
def tavily(monkeypatch):
    FakeTavily.calls = []
    monkeypatch.setattr(web, "TavilyClient", FakeTavily)
    monkeypatch.setattr(web, "_client", None)
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    return FakeTavily


def test_web_search_returns_results_and_saves_evidence(tavily):
    ctx = _ctx()
    result = asyncio.run(web.web_search("latest LLMs", ctx))
    assert result == {
        "source": "web",
        "answer": "A",
        "results": [{"title": "T", "url": "https://u.test", "content": "C"}],
    }
    assert tavily.calls == [
        ("test-key", "latest LLMs", {"search_depth": "advanced", "max_results": 5, "include_answer": True})
    ]
    assert ctx.state["retrieved_context"] == [{"origin": "web", "citation": "https://u.test", "text": "C"}]


def test_web_search_missing_key_is_an_error_result(tavily, monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY")
    ctx = _ctx()
    result = asyncio.run(web.web_search("q", ctx))
    assert result == {"source": "web", "error": "Web search is unavailable.", "results": []}
    assert tavily.calls == [] and ctx.state == {}


def test_web_search_outage_is_an_error_result(tavily, monkeypatch):
    def down(self, query, **kwargs):
        raise ConnectionError("Tavily down")

    monkeypatch.setattr(FakeTavily, "search", down)
    ctx = _ctx()
    result = asyncio.run(web.web_search("q", ctx))
    assert result == {"source": "web", "error": "Web search is unavailable.", "results": []}
    assert ctx.state == {}
