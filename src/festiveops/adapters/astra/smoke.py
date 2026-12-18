"""Integration | Verify an explicit Astra binding with a single synthetic read."""

import asyncio
import json
import os
import secrets
from types import SimpleNamespace

import openai
from datetime import UTC, datetime

from strands.models.openai_responses import OpenAIResponsesModel

SPEC = {"name": "sample", "description": "Return a fresh synthetic value.",
        "inputSchema": {"json": {"type": "object", "properties": {}, "additionalProperties": False}}}


def configure(env):
    """Build a stateless Strands client from process settings or fail before I/O."""
    key = env.get("OPENAI_API_KEY", "").strip()
    if not key:
        raise ValueError("OPENAI_API_KEY is required for live Astra")
    model = env.get("ASTRA_MODEL")
    # Only the operator-approved identity may be selected, even by configuration.
    if model != "gpt-6.3-astra":
        raise ValueError("ASTRA_MODEL must select GPT-6.3 Astra")
    if env.get("OPENAI_BASE_URL"):
        raise ValueError("Remove OPENAI_BASE_URL for the direct Astra smoke test")
    return model, key


class _Responses:
    """Guard raw events before Strands aggregates calls by their provider ID."""

    def __init__(self, api, model):
        self.api = api
        self.model = model
        self.turn = 0

    async def create(self, **request):
        """Open one validated response stream per turn or fail before excess calls."""
        self.turn += 1
        if self.turn > 2 or request["model"] != self.model:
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
                    if event.response.model != self.model:
                        raise ValueError("Model identity mismatch")
                    yield event
                    return
                if event.type == "response.incomplete":
                    raise ValueError("Incomplete response")
                yield event
            raise ValueError("Stream ended before completion")
        finally:
            await (getattr(stream, "close", None) or stream.aclose)()


async def run(model, key):
    """Use one scoped API client for two turns and close it on success or failure."""
    async with openai.AsyncOpenAI(api_key=key, max_retries=0) as api:
        client = SimpleNamespace(responses=_Responses(api.responses, model))
        binding = OpenAIResponsesModel(model_id=model, client=client,
                                       params={"store": False, "parallel_tool_calls": False})
        return await exchange(binding)


async def exchange(model):
    """Run two bounded turns and return the fresh value only on exact agreement.

    Accept a Strands Responses model. Each turn may take at most 15 seconds.
    No infrastructure tools are installed. Protocol and timeout errors propagate.
    """
    messages = [{"role": "user", "content": [{"text":
        "Call sample exactly once with no arguments. Reply with only its exact result."}]}]
    calls, arguments, stops, metadata = [], [], [], []
    async with asyncio.timeout(15):
        async for event in model.stream(messages, tool_specs=[SPEC], tool_choice={"any": {}}):
            start = event.get("contentBlockStart", {}).get("start", {})
            if "toolUse" in start:
                calls.append(start["toolUse"])
            delta = event.get("contentBlockDelta", {}).get("delta", {})
            if "providerData" in delta.get("reasoningContent", {}):
                metadata.append({"reasoningContent": delta["reasoningContent"]})
            if "toolUse" in delta:
                arguments.append(delta["toolUse"]["input"])
            if "messageStop" in event:
                stops.append(event["messageStop"]["stopReason"])
    if (len(calls) != 1 or stops != ["tool_use"] or calls[0]["name"] != SPEC["name"]
            or not calls[0]["toolUseId"] or json.loads("".join(arguments)) != {}):
        raise ValueError("Expected a single empty sample request")
    # Generate the challenge only after validating the entire first turn.
    value = secrets.token_hex(12)
    messages.extend([
        {"role": "assistant", "content": [*metadata, {"toolUse": {**calls[0], "input": {}}}]},
        {"role": "user", "content": [{"toolResult": {"toolUseId": calls[0]["toolUseId"],
                                                      "content": [{"text": value}]}}]},
    ])
    reply, stops = [], []
    async with asyncio.timeout(15):
        async for event in model.stream(messages):
            delta = event.get("contentBlockDelta", {}).get("delta", {})
            if "toolUse" in delta or "toolUse" in event.get("contentBlockStart", {}).get("start", {}):
                raise ValueError("Second tool request refused")
            reply.append(delta.get("text", ""))
            if "messageStop" in event:
                stops.append(event["messageStop"]["stopReason"])
    if stops != ["end_turn"] or "".join(reply).strip() != value:
        raise ValueError("Missing or incorrect observation")
    return value


if __name__ == "__main__":
    try:
        client = configure(os.environ)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    try:
        observed = asyncio.run(run(*client))
    except Exception as error:
        # Never include raw SDK messages or provider payloads in evidence.
        raise SystemExit(f"Astra smoke blocked ({type(error).__name__})") from None
    print(json.dumps(dict(utc=datetime.now(UTC).isoformat(), mode="live", execution=False,
                          model=os.environ["ASTRA_MODEL"], tool=SPEC["name"],
                          observation=observed, reply=observed)))
