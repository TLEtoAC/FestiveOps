"""Phase 5 | Verify StrandsDecisionProvider parsing, scope enforcement and timeouts."""

import json
import time
from contextlib import asynccontextmanager

import pytest

from festiveops.adapters.llm.provider import StrandsDecisionProvider
from festiveops.core.contracts import DecisionContext, Observation, Proposal, ReadRequest

_ENV = {"LLM_PROVIDER": "gemini", "LLM_MODEL": "gemini-2.5-flash", "GEMINI_API_KEY": "test-key"}


def _fake_bind(payload_text: str):
    class _Model:
        async def stream(self, _messages):
            """Yield one complete text response."""
            yield {"contentBlockDelta": {"delta": {"text": payload_text}}}
            yield {"messageStop": {"stopReason": "end_turn"}}

    @asynccontextmanager
    async def _ctx(_settings):
        yield _Model()

    return _ctx


def test_provider_returns_validated_read_and_proposal():
    """Accept valid ReadRequest and Proposal citing known evidence IDs."""
    read_json = json.dumps({"schema_version": 1, "kind": "read", "tool": "read_checkout", "evidence_ids": [],
                            "reasoning": "No observation yet; read checkout latency."})
    p1 = StrandsDecisionProvider(_ENV, bind_fn=_fake_bind(read_json))
    req = p1.decide(DecisionContext(evidence_ids=()), frozenset({"read_checkout", "set_replicas"}), time.monotonic() + 10)
    assert isinstance(req, ReadRequest) and req.tool == "read_checkout"

    obs = Observation(id="obs-1", at=0, value=1400, capacity=1, generation=1, unit="ms")
    prop_json = json.dumps({
        "schema_version": 1,
        "kind": "propose",
        "target": "checkout",
        "action": "set_replicas",
        "desired": 2,
        "generation": 1,
        "evidence_ids": ["obs-1"],
        "reason": "cpu_saturation",
        "reasoning": "p95 latency is 1400 ms above the 800 ms target with one replica.",
    })
    p2 = StrandsDecisionProvider(_ENV, bind_fn=_fake_bind(prop_json))
    prop = p2.decide(
        DecisionContext(evidence_ids=("obs-1",), observations=(obs,)),
        frozenset({"read_checkout", "set_replicas"}),
        time.monotonic() + 10,
    )
    assert isinstance(prop, Proposal) and prop.desired == 2


def test_provider_rejects_unknown_evidence_and_expired_deadline():
    """Reject hallucinated evidence IDs and expired deadlines without fallback."""
    bad_prop = json.dumps({
        "schema_version": 1,
        "kind": "propose",
        "target": "checkout",
        "action": "set_replicas",
        "desired": 2,
        "generation": 1,
        "evidence_ids": ["obs-999"],
        "reason": "guess",
        "reasoning": "No supporting observation exists.",
    })
    provider = StrandsDecisionProvider(_ENV, bind_fn=_fake_bind(bad_prop))
    with pytest.raises(ValueError, match="out of scope"):
        provider.decide(DecisionContext(evidence_ids=("obs-1",)), frozenset({"set_replicas"}), time.monotonic() + 10)
    with pytest.raises(TimeoutError):
        provider.decide(DecisionContext(evidence_ids=()), frozenset({"read_checkout"}), time.monotonic() - 1)
    valid_read = json.dumps({"schema_version": 1, "kind": "read", "tool": "read_checkout",
                             "evidence_ids": (), "reasoning": "Need a fresh observation."})
    valid_prop = json.dumps({
        "schema_version": 1, "kind": "propose", "target": "checkout", "action": "set_replicas",
        "desired": 2, "generation": 1, "evidence_ids": ["obs-1"], "reason": "cpu_saturation",
        "reasoning": "p95 latency is 1400 ms above the 800 ms target with one replica.",
    })
    for payload in (
        {k: v for k, v in json.loads(valid_read).items() if k != "reasoning"},
        {**json.loads(valid_prop), "reasoning": "   "},
        {**json.loads(valid_prop), "reasoning": "two\nlines"},
    ):
        with pytest.raises(ValueError):
            StrandsDecisionProvider(_ENV, bind_fn=_fake_bind(json.dumps(payload))).decide(
                DecisionContext(evidence_ids=("obs-1",)), frozenset({"read_checkout", "set_replicas"}),
                time.monotonic() + 10,
            )
