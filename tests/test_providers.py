"""Evaluation | Exercise Gemini and compatible chat with offline SDK responses."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from openai.types.chat import ChatCompletion

from festiveops.adapters.llm.config import configure
from festiveops.adapters.llm.smoke import run


@pytest.mark.parametrize("url", ["", "http://host", "https://user:pass@host", "https://host?key=x",
                                 "https://host#frag", "file:///path", "https://host:99999"])
def test_endpoint(url):
    """Reject unsafe custom endpoints before any credential leaves the process."""
    with pytest.raises(ValueError):
        configure(dict(LLM_PROVIDER="compatible", LLM_MODEL="m", LLM_BASE_URL=url, LLM_API_KEY="stub"))


@pytest.mark.parametrize("provider", ["openai", "gemini", "compatible", "unknown"])
def test_no_fallback(provider):
    """Never substitute a key or use a custom URL for a named provider."""
    env = dict(LLM_PROVIDER=provider, LLM_MODEL="m", LLM_BASE_URL="https://gateway.example/v1/",
               OPENAI_API_KEY="openai-only", GEMINI_API_KEY="gemini-only")
    with pytest.raises(ValueError):
        configure(env)


@pytest.mark.parametrize("provider", ["gemini", "compatible"])
@pytest.mark.parametrize("case", ["ok", "batch", "identity", "incomplete", "extra"])
def test_chat(monkeypatch, provider, case):
    """Replay Chat Completions and check both credential isolation and tool boundaries."""
    env = dict(LLM_PROVIDER=provider, LLM_MODEL="family/model", LLM_RESPONSE_MODEL="version",
               OPENAI_API_KEY="unrelated", GEMINI_API_KEY="google-only", LLM_API_KEY="gateway-only")
    if provider == "compatible":
        env["LLM_BASE_URL"] = "https://gateway.example/v1/"
    settings = configure(env)
    assert settings.key not in repr(settings)
    requests = []

    async def _create(**request):
        requests.append(request)
        assert request["model"] == "family/model" and request["stream"] is False
        tool = dict(type="function", id="call_1", function=dict(name="sample", arguments="{}"),
                    extra_content={"google": {"thought_signature": "opaque"}})
        message = dict(role="assistant")
        if len(requests) == 1:
            assert request["tools"][0]["function"]["name"] == "sample"
            message["tool_calls"] = [tool] * (2 if case == "batch" else 1)
            reason = "tool_calls"
        else:
            assert "tools" not in request
            assistant, result = request["messages"][-2:]
            assert assistant["tool_calls"][0]["extra_content"] == tool["extra_content"]
            assert result["tool_call_id"] == "call_1"
            assert "fresh" in str(result["content"])
            message["content"] = "fresh"
            if case == "extra":
                message["tool_calls"] = [tool]
            reason = "length" if case == "incomplete" else "stop"
        return ChatCompletion(id="test", created=0, object="chat.completion",
                              model="wrong" if case == "identity" else "version",
                              choices=[dict(index=0, message=message, finish_reason=reason)])

    def _client(**kwargs):
        if provider == "gemini":
            assert kwargs["base_url"] == "https://generativelanguage.googleapis.com/v1beta/openai/"
            assert kwargs["api_key"] == "google-only"
        else:
            assert kwargs["base_url"] == env["LLM_BASE_URL"]
            assert kwargs["api_key"] == "gateway-only"
        client = AsyncMock()
        client.__aenter__.return_value.chat.completions.create = _create
        return client

    monkeypatch.setattr("openai.AsyncOpenAI", _client)
    monkeypatch.setattr("secrets.token_hex", lambda size: "fresh")
    if case == "ok":
        assert asyncio.run(run(settings)) == "fresh"
    else:
        with pytest.raises(ValueError):
            asyncio.run(run(settings))
    assert len(requests) == (1 if case in {"batch", "identity"} else 2)


@pytest.mark.parametrize("name", ["OPENAI_CUSTOM_HEADERS", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID",
                                  "OPENAI_ADMIN_KEY", "OPENAI_BASE_URL"])
def test_ambient_headers(monkeypatch, name):
    """Abort even when an SDK environment override appears after configuration."""
    settings = configure(dict(LLM_PROVIDER="gemini", LLM_MODEL="m", GEMINI_API_KEY="stub"))
    monkeypatch.setenv(name, "private-value")
    with pytest.raises(ValueError, match=name) as exc:
        asyncio.run(run(settings))
    assert "private-value" not in str(exc.value)
