"""ObservabilityPlugin metrics, driven through its hooks with stand-in objects."""
import asyncio
from types import SimpleNamespace as NS

from src.observability.plugin import ObservabilityPlugin


def _usage(p, c, th=0, tot=None):
    return NS(usage_metadata=NS(prompt_token_count=p, candidates_token_count=c,
                                thoughts_token_count=th, total_token_count=tot))


def _run(plugin):
    async def go():
        await plugin.before_run_callback(invocation_context=NS(session=NS(id="t")))
        orch = NS(name="Orchestrator")
        await plugin.before_agent_callback(agent=orch, callback_context=NS(state={}))
        await plugin.after_model_callback(callback_context=None, llm_response=_usage(100, 5))
        await plugin.after_agent_callback(agent=orch, callback_context=NS(state={"query_type": " BOTH "}))

        rag, web = NS(name="rag_search"), NS(name="web_search")
        corpus = {"source": "corpus", "results": [{"score": 0.8}, {"score": 0.6}]}
        webres = {"source": "web", "results": [{"url": "u1"}, {"url": "u2"}, {"url": "u3"}]}
        await plugin.before_tool_callback(tool=rag, tool_args={"query": "q"}, tool_context=None)
        await plugin.before_tool_callback(tool=web, tool_args={"query": "q"}, tool_context=None)
        await plugin.after_tool_callback(tool=rag, tool_args={"query": "q"}, tool_context=None, result=corpus)
        await plugin.after_tool_callback(tool=web, tool_args={"query": "q"}, tool_context=None, result=webres)
        # A failed search (error result) still counts as a call but adds no scores.
        err = {"source": "corpus", "error": "Corpus search is unavailable.", "results": []}
        await plugin.before_tool_callback(tool=rag, tool_args={"query": "q2"}, tool_context=None)
        await plugin.after_tool_callback(tool=rag, tool_args={"query": "q2"}, tool_context=None, result=err)

        await plugin.after_model_callback(callback_context=None, llm_response=_usage(200, 50, 10, 260))
        await plugin.after_model_callback(callback_context=None, llm_response=NS(usage_metadata=None))
        await plugin.after_run_callback(invocation_context=None)
    asyncio.run(go())


def test_metrics_aggregate_a_run():
    plugin = ObservabilityPlugin(persist=False)
    _run(plugin)
    m = plugin.metrics
    assert m["route"] == "BOTH"
    assert m["tool_calls"] == {"rag_search": 2, "web_search": 1}
    assert m["retrieval"] == {"n": 2, "top": 0.8, "mean": 0.7}
    # Missing total_token_count falls back to the sum of the parts.
    assert m["tokens"] == {"prompt": 300, "candidates": 55, "thoughts": 10, "total": 365}
    assert m["n_steps"] == 4  # 1 agent + 3 tool steps
    assert m["total_ms"] >= 0
    assert plugin.trace_path is None  # persist=False writes no file


def test_summary_mentions_key_numbers():
    plugin = ObservabilityPlugin(persist=False)
    _run(plugin)
    text = plugin.summary()
    assert "route:          BOTH" in text
    assert "rag_searchx2" in text and "web_searchx1" in text
    assert "365 total" in text


def test_new_run_resets_metrics():
    plugin = ObservabilityPlugin(persist=False)
    _run(plugin)
    _run(plugin)
    assert plugin.metrics["tool_calls"] == {"rag_search": 2, "web_search": 1}


def test_persist_writes_trace(tmp_path, monkeypatch):
    monkeypatch.setattr("src.observability.plugin.LOG_DIR", tmp_path)
    plugin = ObservabilityPlugin(persist=True)
    _run(plugin)
    assert plugin.trace_path == tmp_path / "trace-t.jsonl"
    lines = plugin.trace_path.read_text(encoding="utf-8").splitlines()
    assert '"event": "start"' in lines[0] and '"event": "end"' in lines[-1]
