"""ADK tool: live web search via Tavily.

Complements the static paper corpus with current / post-publication information
("latest", "2026", recent releases) the papers can't contain. Like rag_search, it
appends its results to session state `retrieved_context` so the Reviewer checks
web-sourced claims against the actual snippets too.
"""
import asyncio
import logging
import os

from google.adk.tools import ToolContext
from tavily import TavilyClient

from src.config import RETRIEVED_CONTEXT

MAX_RESULTS = 5
_client: TavilyClient | None = None
log = logging.getLogger(__name__)


def _get_client() -> TavilyClient:
    """Lazily build one Tavily client (key read at call time, after .env loads)."""
    global _client
    if _client is None:
        key = os.getenv("TAVILY_API_KEY")
        if not key:
            raise RuntimeError("TAVILY_API_KEY is not set")
        _client = TavilyClient(api_key=key)
    return _client


async def web_search(query: str, tool_context: ToolContext) -> dict:
    """Search the live web for current or recent information.

    Use this for the latest developments, recent releases, news, or anything that
    post-dates the corpus papers (signals: "latest", "recent", "2025", "2026",
    "newest", "today", or named systems/events that came after the literature).

    Args:
        query: A focused natural-language search query.

    Returns:
        A dict with `source` = "web", `answer` (Tavily's short synthesis), and
        `results`, a list of {title, url, content} snippets. If web search is
        unavailable, `results` is empty and `error` explains why.
    """
    try:
        # The Tavily client is blocking; ADK runs tools on the event loop, so
        # run the search in a thread to keep other requests responsive.
        resp = await asyncio.to_thread(
            _get_client().search,
            query,
            search_depth="advanced",
            max_results=MAX_RESULTS,
            include_answer=True,
        )
    except Exception:
        # Missing key, Tavily down, quota hit, etc. Return an error result so
        # the agent can fall back instead of the request failing with a 500.
        log.exception("web_search failed")
        return {"source": "web", "error": "Web search is unavailable.", "results": []}
    results = [
        {"title": r.get("title"), "url": r.get("url"), "content": r.get("content")}
        for r in resp.get("results", [])
    ]
    evidence = list(tool_context.state.get(RETRIEVED_CONTEXT, []))
    evidence.extend(
        {"origin": "web", "citation": r["url"], "text": r["content"]} for r in results
    )
    tool_context.state[RETRIEVED_CONTEXT] = evidence
    return {"source": "web", "answer": resp.get("answer"), "results": results}
