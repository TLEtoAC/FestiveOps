"""Phase 5 | Ask one configured provider about four closed checkout minutes, read-only."""

import argparse
import asyncio
import json
import math
import os
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .llm.binding import bind
from .llm.config import configure

_FIELDS = ("attempted", "completed", "failed", "probesuccess", "heartbeat", "targetresponsetime", "cpu")
_SPEC = {"name": "read_checkout", "description": "Read four complete checkout minutes, oldest first.",
         "inputSchema": {"json": {"type": "object", "properties": {}, "additionalProperties": False}}}
_PROMPT = """Call read_checkout exactly once with no arguments. Respond only with JSON
{"diagnosis":"value","evidence_id":"id from one supporting minute"}. Allowed diagnoses:
saturation (CPU above 75 percent), unavailable (errors above 1 percent or probe failure),
slow_dependency (p95 above 0.8 seconds at CPU <=75 percent with good availability),
healthy (all four minutes within objectives), uncertain (ambiguous evidence).
targetresponsetime is p95 in seconds. These are symptoms and hypotheses only.
Return a raw JSON object starting with { and ending with }. No Markdown, code fences or commentary."""


class _Finding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    diagnosis: Literal["saturation", "unavailable", "slow_dependency", "healthy", "uncertain"]
    evidence_id: str


def _window(evidence, end):
    last = datetime.strptime(f"{evidence['dateUTC']} {end}", "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
    if (end != last.strftime("%H:%M") or last + timedelta(minutes=1) > datetime.now(UTC)
            or (last - timedelta(minutes=3)).date() != last.date()):
        raise ValueError("Expected four elapsed minutes in the same UTC day")
    rows = []
    for offset in range(3, -1, -1):
        label = (last - timedelta(minutes=offset)).strftime("%H:%M")
        values = [evidence["series"][field][label] for field in _FIELDS]
        if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in values):
            raise ValueError("Invalid measurement")
        # ECS reports utilization relative to allocated CPU. Keep the raw finite measurement.
        attempted, completed, failed, probe, heartbeat = values[:5]
        if (not all(float(n).is_integer() for n in values[:3]) or attempted < 100
                or attempted != completed + failed or probe not in (0, 1) or heartbeat != 1):
            raise ValueError("Incomplete minute")
        rows.append(dict(zip(_FIELDS, values), evidence_id=secrets.token_hex(6)))
    return rows


def _supported(row):
    supported = {"uncertain"}
    if row["cpu"] > 75:
        supported.add("saturation")
    if not row["probesuccess"] or row["failed"] / row["attempted"] > 0.01:
        supported.add("unavailable")
    elif row["targetresponsetime"] > 0.8 and row["cpu"] <= 75:
        supported.add("slow_dependency")
    if len(supported) == 1:
        supported.add("healthy")
    return supported


async def _exchange(model, rows):
    messages = [{"role": "user", "content": [{"text": _PROMPT}]}]
    calls, arguments, stops, metadata = [], [], [], []
    async for event in model.stream(messages, tool_specs=[_SPEC], tool_choice={"any": {}}):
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
    if (len(calls) != 1 or stops != ["tool_use"] or calls[0]["name"] != _SPEC["name"]
            or not calls[0]["toolUseId"] or json.loads("".join(arguments)) != {}):
        raise ValueError("Expected one argument-free telemetry read")
    messages.extend([
        {"role": "assistant", "content": [*metadata, {"toolUse": {**calls[0], "input": {}}}]},
        {"role": "user", "content": [{"toolResult": {"toolUseId": calls[0]["toolUseId"],
                                                      "content": [{"text": json.dumps(rows)}]}}]},
    ])
    reply, stops = [], []
    async for event in model.stream(messages):
        delta = event.get("contentBlockDelta", {}).get("delta", {})
        if "toolUse" in delta or "toolUse" in event.get("contentBlockStart", {}).get("start", {}):
            raise ValueError("Further reads refused")
        reply.append(delta.get("text", ""))
        if "messageStop" in event:
            stops.append(event["messageStop"]["stopReason"])
    if stops != ["end_turn"]:
        raise ValueError("Incomplete diagnosis")
    finding = _Finding.model_validate_json("".join(reply))
    cited, = [r for r in rows if r["evidence_id"] == finding.evidence_id]
    if finding.diagnosis not in _supported(cited) or (
            finding.diagnosis == "healthy" and any("healthy" not in _supported(r) for r in rows)):
        raise ValueError("Unsupported diagnosis")
    return finding, cited


async def investigate(evidence: dict, end: str, env) -> dict:
    """Validate daily metrics before provider I/O. Propagate failures for escalation."""
    rows = _window(evidence, end)
    settings = configure(env)
    async with asyncio.timeout(30):
        async with bind(settings) as model:
            finding, cited = await _exchange(model, rows)
    return dict(provider=settings.provider, model=settings.expected_model, execution=False,
                diagnosis=finding.diagnosis, evidence=cited, minute_index=rows.index(cited) + 1)


def main():
    """Read exported metrics and emit a sanitized finding or a nonzero escalation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("end", help="Last full UTC minute, HH:MM inclusive")
    args = parser.parse_args()
    try:
        evidence = json.loads(args.file.read_text(encoding="utf-8"))
        result = asyncio.run(investigate(evidence, args.end, os.environ))
    except Exception as exc:
        raise SystemExit(f"Escalated ({type(exc).__name__}). No action taken.") from None
    print(json.dumps(result))


if __name__ == "__main__":
    main()
