"""Phase 5 | Live Strands DecisionProvider returning one validated ReadRequest or Proposal."""

import asyncio
import json
import time

from festiveops.core.contracts import DecisionContext, Proposal, ReadRequest

from .binding import bind_decision as bind
from .config import configure

_SYSTEM = (
    "You are an incident investigator for a checkout service. Return ONLY one JSON object matching either:\n"
    '1) {"schema_version":1,"kind":"read","tool":"read_checkout","evidence_ids":[...],'
    '"reasoning":"<why a measurement is needed>"}\n'
    '2) {"schema_version":1,"kind":"propose","target":"<target>","action":"<allowed_action>",'
    '"desired":<int>,"generation":<int>,"evidence_ids":["<existing_obs_id>"],'
    '"reason":"<identifier>","reasoning":"<why this change is needed>"}\n'
    "When observations are present and allowed_tools includes an action other than read_checkout, "
    "propose that action instead of repeating a read. Use kind=read only when more measurement is needed. "
    "Allowed sale actions: target=checkout action=set_replicas with desired = latest capacity + 1; "
    "target=payment action=restore_payment_capacity with desired = 1; "
    "target=payment action=switch_upstream with desired = 1. "
    "Set generation to the latest observation's generation. "
    "Cite only evidence_ids present in the context and include the latest observation id. "
    "reason must be one identifier without spaces, such as high_latency. "
    "reasoning must be one concise sentence with no newlines citing the observed value, capacity and dependency. "
    "Capacity is a replica count, never a threshold for latency. Compare latency only to the 800 ms "
    "checkout objective, and CPU utilization only to the 75 percent CPU threshold. For scaling, "
    "explain why the measured CPU and dependency status support adding a replica. "
    "Never invent IDs or return prose."
)


def _parse_decision(raw: str, allowed_tools: frozenset[str], known_ids: set[str]) -> ReadRequest | Proposal:
    """Validate strict JSON output as either a scoped ReadRequest or Proposal."""
    data = json.loads(raw)
    if (not isinstance(data, dict) or not isinstance(data.get("reasoning"), str)
            or not data["reasoning"].strip()):
        raise ValueError("Decision reasoning is required")
    kind = data.get("kind")
    if kind == "read":
        req = ReadRequest.model_validate_json(raw)
        if req.tool not in allowed_tools or not set(req.evidence_ids) <= known_ids:
            raise ValueError("ReadRequest out of scope")
        return req
    if kind == "propose":
        prop = Proposal.model_validate_json(raw)
        if prop.action not in allowed_tools or not prop.evidence_ids or not set(prop.evidence_ids) <= known_ids:
            raise ValueError("Proposal out of scope")
        return prop
    raise ValueError("Decision must be read or propose")


class StrandsDecisionProvider:
    """Adapt a configured LLM endpoint via Strands to the core DecisionProvider port."""

    def __init__(self, env: dict[str, str], bind_fn=bind, *, monotonic_deadline: bool = True):
        """Validate provider configuration upfront without making network calls."""
        self.settings = configure(env)
        self._bind = bind_fn
        self._monotonic_deadline = monotonic_deadline

    def decide(
        self,
        context: DecisionContext,
        allowed_tools: frozenset[str],
        deadline: float,
    ) -> ReadRequest | Proposal:
        """Request one typed decision within the monotonic deadline."""
        remaining = (deadline - time.monotonic()) if self._monotonic_deadline else float(deadline)
        if remaining <= 0:
            raise TimeoutError("Decision deadline already expired")
        return asyncio.run(self._ask(context, allowed_tools, min(remaining, 15.0)))

    async def _ask(
        self,
        context: DecisionContext,
        allowed_tools: frozenset[str],
        timeout_seconds: float,
    ) -> ReadRequest | Proposal:
        prompt = json.dumps({
            "previous_outcomes": list(context.history[-3:]),
            "allowed_tools": sorted(allowed_tools),
            "evidence_ids": list(context.evidence_ids),
            "observations": [o.model_dump(mode="json") for o in context.observations],
        })
        if len(prompt.encode()) > 8192:
            raise ValueError("Context limit")
        messages = [{"role": "user", "content": [{"text": f"{_SYSTEM}\n\nContext:\n{prompt}"}]}]
        chunks, stops = [], []
        async with asyncio.timeout(timeout_seconds):
            async with self._bind(self.settings) as model:
                async for event in model.stream(messages):
                    start = event.get("contentBlockStart", {}).get("start", {})
                    delta = event.get("contentBlockDelta", {}).get("delta", {})
                    if "toolUse" in start or "toolUse" in delta:
                        raise ValueError("Unexpected tool call in structured decision turn")
                    if "text" in delta:
                        chunks.append(delta["text"])
                        if sum(map(len, chunks)) > 4096:
                            raise ValueError("Decision limit")
                    if "messageStop" in event:
                        stops.append(event["messageStop"]["stopReason"])
        if stops != ["end_turn"]:
            raise ValueError("Incomplete decision response")
        return _parse_decision("".join(chunks).strip(), allowed_tools, set(context.evidence_ids))
