"""Integration | Replay OpenAI streaming events through the actual Strands adapter."""

import asyncio
import json
from types import SimpleNamespace as Event
from unittest.mock import AsyncMock

import pytest

from festiveops.adapters.llm.smoke import configure, run


@pytest.mark.parametrize("env", [{}, {"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "fixture", "LLM_MODEL": ""},
                                  {"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "fixture", "LLM_MODEL": "gpt-6.3-astra",
                                   "OPENAI_BASE_URL": "override"}])
def test_fail_closed(env):
    """Reject missing credentials, missing models and endpoint overrides locally."""
    with pytest.raises(ValueError):
        configure(env)


@pytest.mark.parametrize("case", ["success", "parallel", "arguments", "wrong", "duplicate", "identity", "truncated"])
def test_exchange(monkeypatch, case):
    """Exercise both turns in memory, rejecting batch calls and mismatched replies."""
    model = configure({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "fixture", "LLM_MODEL": "gpt-6.3-astra"})
    requests = []

    async def _events():
        if len(requests) == 1:
            yield Event(type="response.output_item.done", item={
                "type": "reasoning", "id": "rs_test", "encrypted_content": "opaque"})
            for i in range(2 if case in ("parallel", "duplicate") else 1):
                if case == "duplicate":
                    i = 0
                item = Event(type="function_call", id=str(i), call_id=f"call_{i}", name="sample")
                yield Event(type="response.output_item.added", item=item)
                yield Event(type="response.function_call_arguments.done", item_id=item.id,
                            arguments='{"x":1}' if case == "arguments" else "{}")
        else:
            assert any(item.get("encrypted_content") == "opaque" for item in requests[-1]["input"])
            output = requests[-1]["input"][-1]
            assert output["type"] == "function_call_output" and output["call_id"] == "call_0"
            assert "fixture-value" in json.dumps(output)
            yield Event(type="response.output_text.delta",
                        delta="wrong" if case == "wrong" else "fixture-value")
        if case != "truncated":
            identity = "other" if case == "identity" else "gpt-6.3-astra"
            yield Event(type="response.completed", response=Event(model=identity, output=[]))

    async def _create(**request):
        assert request["model"] == "gpt-6.3-astra" and not request["store"]
        requests.append(request)
        return _events()

    client = AsyncMock()
    client.__aenter__.return_value.responses.create = _create
    monkeypatch.setattr("openai.AsyncOpenAI", lambda **kwargs: client)
    monkeypatch.setattr("secrets.token_hex", lambda size: "fixture-value")
    if case == "success":
        assert asyncio.run(run(model)) == "fixture-value"
    else:
        with pytest.raises(ValueError):
            asyncio.run(run(model))
    assert len(requests) == (1 if case in ("parallel", "arguments", "duplicate", "identity", "truncated") else 2)
