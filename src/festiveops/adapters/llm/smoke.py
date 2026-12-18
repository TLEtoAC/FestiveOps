"""Integration | Prove one live tool exchange with a fresh synthetic observation."""

import asyncio
import json
import os
import secrets
from datetime import UTC, datetime

from .binding import bind
from .config import configure

SPEC = {"name": "sample", "description": "Return a fresh synthetic value.",
        "inputSchema": {"json": {"type": "object", "properties": {}, "additionalProperties": False}}}


async def run(settings):
    """Open the selected binding for a bounded synthetic exchange, propagating errors."""
    async with bind(settings) as model:
        return await exchange(model)


async def exchange(model):
    """Run two bounded turns and return the fresh value only on exact agreement.

    Accept a Strands model. Each turn may take at most 15 seconds.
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
        observed = asyncio.run(run(client))
    except Exception as error:
        # Never include raw SDK messages or provider payloads in evidence.
        raise SystemExit(f"Provider smoke blocked ({type(error).__name__})") from None
    print(json.dumps(dict(utc=datetime.now(UTC).isoformat(), mode="live", execution=False,
                          provider=client.provider, model=client.model, response_model=client.expected_model, tool=SPEC["name"],
                          observation=observed, reply=observed)))
