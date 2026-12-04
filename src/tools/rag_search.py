"""ADK tool: semantic search over the FAISS paper corpus.

Wraps `src.rag.retriever.retrieve()` so the Researcher agent can call it. The
function's docstring + signature ARE the tool spec the LLM sees (ADK builds the
function declaration from them), so the docstring doubles as routing guidance.

Side effect: every hit is appended to session state under `retrieved_context`,
giving the Reviewer the actual evidence to check groundedness against — not just
the draft's word for it. `tool_context: ToolContext` is auto-injected by ADK and
hidden from the LLM's view of the tool.
"""
import asyncio
import logging

from google.adk.tools import ToolContext

from src.config import RETRIEVED_CONTEXT
from src.rag.retriever import citation, retrieve

K = 5  # top-k passages per search
log = logging.getLogger(__name__)


async def rag_search(query: str, tool_context: ToolContext) -> dict:
    """Search the local corpus of AI/ML research papers for relevant passages.

    Use this for established concepts, methods, and results from the literature
    (e.g. attention, transformers, RAG, LoRA, ReAct, scaling laws). Returns the
    top passages, each with a citation ("Title [p.N]") and a relevance score.

    Args:
        query: A focused natural-language search query.

    Returns:
        A dict with `source` = "corpus" and `results`, a list of
        {citation, text, score} ordered most-relevant first. If the corpus is
        unavailable, `results` is empty and `error` explains why.
    """
    try:
        # retrieve() makes a blocking Vertex call; ADK runs tools on the event
        # loop, so run it in a thread to keep other requests responsive.
        hits = await asyncio.to_thread(retrieve, query, k=K)
    except Exception:
        # Missing faiss_index/, embedding API down, etc. Return an error result
        # so the agent can fall back instead of the request failing with a 500.
        log.exception("rag_search failed")
        return {"source": "corpus", "error": "Corpus search is unavailable.", "results": []}
    results = [
        {
            "citation": citation(h),
            "text": h["text"],
            "score": round(h["score"], 3),
        }
        for h in hits
    ]
    # Accumulate evidence for the groundedness Reviewer. Rebuild the list (rather
    # than mutate in place) so ADK records the state delta on assignment.
    evidence = list(tool_context.state.get(RETRIEVED_CONTEXT, []))
    evidence.extend(
        {"origin": "corpus", "citation": r["citation"], "text": r["text"]}
        for r in results
    )
    tool_context.state[RETRIEVED_CONTEXT] = evidence
    return {"source": "corpus", "results": results}
