"""Integration | Bind Strands to one approved endpoint and guard its two smoke turns."""

import os
from contextlib import asynccontextmanager
from types import SimpleNamespace

import openai
from strands.models.openai import OpenAIModel
from strands.models.openai_responses import OpenAIResponsesModel


from .config import check_environment


class _Responses:
    """Guard raw events before Strands aggregates calls by their provider ID."""

    def __init__(self, api, settings):
        self.api = api
        self.settings = settings
        self.turn = 0

    async def create(self, **request):
        """Open one validated response stream per turn or fail before excess calls."""
        self.turn += 1
        if self.turn > 2 or request["model"] != self.settings.model:
            raise ValueError("Unexpected model request")
        stream = await self.api.create(**request)
        return self._events(stream)

    async def _events(self, stream):
        count = 0
        try:
            async for event in stream:
                if event.type == "response.output_item.added" and event.item.type == "function_call":
                    count += 1
                    if count > 1 or self.turn != 1 or not event.item.call_id:
                        raise ValueError("Unexpected tool batch")
                if event.type == "response.completed":
                    if event.response.model != self.settings.expected_model:
                        raise ValueError("Model identity mismatch")
                    yield event
                    return
                if event.type == "response.incomplete":
                    raise ValueError("Incomplete response")
                yield event
            raise ValueError("Stream ended before completion")
        finally:
            await (getattr(stream, "close", None) or stream.aclose)()


class _Chat:
    """Validate whole Chat Completions before Strands normalizes any choice."""

    def __init__(self, api, settings):
        self.api = api
        self.settings = settings
        self.turn = 0
        self.signature = None

    async def create(self, **request):
        """Submit one non-streaming turn and reject ambiguous tool or identity results."""
        self.turn += 1
        if self.turn > 2 or request["model"] != self.settings.model or request["stream"]:
            raise ValueError("Unexpected chat request")
        if self.turn == 2:
            request.pop("tools", None)
            # Gemini requires its opaque signature on the original assistant call.
            if self.signature:
                call = request["messages"][-2]["tool_calls"][0]
                call["extra_content"] = {"google": {"thought_signature": self.signature}}
        result = await self.api.create(**request)
        if result.model != self.settings.expected_model or len(result.choices) != 1:
            raise ValueError("Unexpected model or choice count")
        choice = result.choices[0]
        calls = choice.message.tool_calls or []
        if self.turn == 1:
            if (choice.finish_reason != "tool_calls" or len(calls) != 1
                    or calls[0].type != "function" or not calls[0].id):
                raise ValueError("Expected a single completed function call")
            extra = getattr(calls[0], "extra_content", None) or {}
            self.signature = extra.get("google", {}).get("thought_signature")
        elif calls or choice.finish_reason != "stop":
            raise ValueError("Expected a complete final response")
        return result


@asynccontextmanager
async def bind_decision(settings):
    """Use JSON text turns independently of the smoke test's two-turn tool protocol."""
    check_environment(settings.provider, os.environ)
    async with openai.AsyncOpenAI(api_key=settings.key, base_url=settings.endpoint,
                                  max_retries=0, http_client=openai.DefaultAsyncHttpxClient(
                                      follow_redirects=False)) as api:
        async def _request(**kwargs):
            response = await api.chat.completions.create(**kwargs)
            if response.model != settings.expected_model or len(response.choices) != 1:
                raise ValueError("Model identity or choice count mismatch")
            choice = response.choices[0]
            if choice.finish_reason != "stop" or choice.message.tool_calls:
                raise ValueError("Expected one complete text decision")
            return response

        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_request)))
        yield OpenAIModel(model_id=settings.model, client=client, stream=False,
                          params={"max_completion_tokens": 512})


@asynccontextmanager
async def bind(settings):
    """Yield an isolated two-turn Strands model and close its HTTP client on exit."""
    check_environment(settings.provider, os.environ)
    async with openai.AsyncOpenAI(api_key=settings.key, base_url=settings.endpoint,
                                  max_retries=0, http_client=openai.DefaultAsyncHttpxClient(
                                      follow_redirects=False)) as api:
        if settings.provider == "openai":
            client = SimpleNamespace(responses=_Responses(api.responses, settings))
            yield OpenAIResponsesModel(model_id=settings.model, client=client,
                                       params={"store": False, "parallel_tool_calls": False})
        else:
            guard = _Chat(api.chat.completions, settings)
            client = SimpleNamespace(chat=SimpleNamespace(completions=guard))
            yield OpenAIModel(model_id=settings.model, client=client, stream=False)
