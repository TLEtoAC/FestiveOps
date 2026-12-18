"""Core | Exercise the provider boundary with a test-only, deterministic replay."""

from dataclasses import dataclass
from math import isfinite
from typing import Literal

import pytest
from pydantic import ValidationError

from festiveops.core.contracts import DecisionContext, ReadRequest
from festiveops.core.ports import DecisionProvider


@dataclass(frozen=True)
class ReplayProvider:
    """Replay one immutable read at a fixed monotonic instant, with no I/O."""

    request: ReadRequest
    now: float
    mode: Literal["replay"] = "replay"

    def decide(
        self,
        context: DecisionContext,
        allowed_tools: frozenset[str],
        deadline: float,
    ) -> ReadRequest:
        """Check scope and monotonic seconds, returning the same read on retry.

        Raise TimeoutError for an expired or invalid deadline and ValueError
        for unsupported tools or references. No state changes or tool calls.
        """
        if not isfinite(deadline) or deadline <= self.now:
            raise TimeoutError("replay deadline exceeded")
        if self.request.tool not in allowed_tools:
            raise ValueError("unregistered tool")
        if not set(self.request.evidence_ids).issubset(context.evidence_ids):
            raise ValueError("unknown evidence")
        return self.request


@pytest.fixture
def replay() -> ReplayProvider:
    """Construct an isolated replay at ten monotonic seconds without external calls."""
    return ReplayProvider(ReadRequest(tool="sample", evidence_ids=("obs-1",)), now=10)


def test_replay_is_explicit_and_repeatable(replay: ReplayProvider) -> None:
    """Check that repeating a valid turn yields the same typed request without I/O."""
    provider: DecisionProvider = replay
    context = DecisionContext(evidence_ids=("obs-1",))
    assert replay.mode == "replay"
    for _ in range(2):
        assert provider.decide(context, frozenset({"sample"}), 11) == replay.request


@pytest.mark.parametrize("deadline", [9, 10, float("nan"), float("inf")])
def test_deadline(replay: ReplayProvider, deadline: float) -> None:
    """Reject unbounded and exhausted turns using fixed seconds, without sleeping."""
    with pytest.raises(TimeoutError):
        replay.decide(DecisionContext(evidence_ids=("obs-1",)), frozenset({"sample"}), deadline)


def test_scope(replay: ReplayProvider) -> None:
    """Verify that missing permission or evidence prevents returning the read."""
    with pytest.raises(ValueError, match="unregistered tool"):
        replay.decide(DecisionContext(evidence_ids=("obs-1",)), frozenset(), 11)
    with pytest.raises(ValueError, match="unknown evidence"):
        replay.decide(DecisionContext(evidence_ids=()), frozenset({"sample"}), 11)


def test_reject_extra_operations() -> None:
    """Ensure a read cannot smuggle a second operation through an extra field."""
    with pytest.raises(ValidationError):
        ReadRequest.model_validate({"tool": "sample", "evidence_ids": (), "action": "write"})
