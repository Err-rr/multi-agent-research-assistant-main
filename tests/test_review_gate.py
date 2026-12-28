"""verdict_passed (the loop's exit rule) and the ReviewGate agent built on it."""
import asyncio
from types import SimpleNamespace

import pytest

from src.agents.review_gate import ReviewGate
from src.config import REVIEW_VERDICT, verdict_passed


@pytest.mark.parametrize(
    "verdict",
    ["PASS", "pass", "  PASS - all claims grounded", "\nPass: looks good", "PASSED"],
)
def test_verdict_passed_true(verdict):
    assert verdict_passed(verdict) is True


@pytest.mark.parametrize(
    "verdict",
    [None, "", "FAIL", "FAIL: claim 2 is not in the sources", "Not a PASS", "The answer passes", 0],
)
def test_verdict_passed_false(verdict):
    assert verdict_passed(verdict) is False


def _run_gate(verdict):
    gate = ReviewGate(name="ReviewGate")
    ctx = SimpleNamespace(session=SimpleNamespace(state={REVIEW_VERDICT: verdict}))

    async def collect():
        return [ev async for ev in gate._run_async_impl(ctx)]

    return asyncio.run(collect())


def test_gate_escalates_on_pass():
    (event,) = _run_gate("PASS - grounded")
    assert event.actions.escalate is True
    assert "exit loop" in event.content.parts[0].text


@pytest.mark.parametrize("verdict", ["FAIL: missing citation", None])
def test_gate_does_not_escalate_on_fail_or_missing(verdict):
    (event,) = _run_gate(verdict)
    assert not event.actions.escalate
    assert "revise" in event.content.parts[0].text
