"""Run the installed Strands text adapter with a deterministic HTTP boundary."""

import json
import time
from unittest.mock import AsyncMock

import pytest
from openai.types.chat import ChatCompletion

from festiveops.adapters.llm.provider import StrandsDecisionProvider
from festiveops.core.contracts import DecisionContext, ReadRequest


@pytest.mark.parametrize("identity", ["selected", "unexpected"])
def test_decision_transport(monkeypatch, identity):
    """Use one JSON decision rather than requiring the smoke-test challenge protocol."""
    client = AsyncMock()
    reply = dict(kind="read", tool="read_checkout", evidence_ids=[], reasoning="Initial checkout measurement required.")
    completion = ChatCompletion(id="offline", created=0, object="chat.completion", model=identity,
        choices=[dict(index=0, finish_reason="stop", message=dict(role="assistant", content=json.dumps(reply)))],
        usage=dict(prompt_tokens=10, completion_tokens=10, total_tokens=20))
    send = client.__aenter__.return_value.chat.completions.create
    send.return_value = completion
    monkeypatch.setattr("openai.AsyncOpenAI", lambda **kwargs: client)
    provider = StrandsDecisionProvider(dict(LLM_PROVIDER="gemini", LLM_MODEL="selected", GEMINI_API_KEY="stub"))
    args = DecisionContext(evidence_ids=()), frozenset(["read_checkout"]), time.monotonic() + 10
    if identity == "selected":
        assert isinstance(provider.decide(*args), ReadRequest)
    else:
        with pytest.raises(ValueError):
            provider.decide(*args)
    assert send.await_count == 1
