"""Core | Deny unsafe synthetic capacity changes before actuator dispatch."""

from .contracts import Objective, Observation, Proposal


def evaluate(obj: Objective, proposal: Proposal, samples: tuple[Observation, ...], now: int) -> str:
    """Return a replay policy rule from immutable facts at a virtual second."""
    if proposal.target != obj.target or proposal.action != obj.action:
        return "deny_scope"
    if not samples or not set(proposal.evidence_ids) <= {s.id for s in samples}:
        return "deny_evidence"
    current = samples[-1]
    if current.id not in proposal.evidence_ids or current.at != now or current.unit != obj.unit:
        return "deny_evidence"
    if proposal.generation != current.generation:
        return "deny_generation"
    if proposal.desired != current.capacity + 1 or proposal.desired > obj.max_capacity:
        return "deny_capacity"
    if current.value < obj.below:
        return "deny_healthy"
    return "allow_increment"
