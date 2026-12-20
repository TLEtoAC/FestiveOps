"""Sale policy and bounded transitions shared by scheduled execution and offline trials."""

import hashlib
import json
import time

from festiveops.core.contracts import DecisionContext, Objective, Observation, Proposal, ReadRequest
from festiveops.core.runner import Runner

OBJECTIVE = Objective(target="checkout", read="read_checkout", action="set_replicas",
    unit="ms", below=801, windows=3, window_seconds=60, max_capacity=3,
    deadline_seconds=900, max_reads=20, max_turns=12, max_changes=2)


def candidate(f):
    """Return the only admissible change for this fresh snapshot, or no authority."""
    if f["route"] not in ("primary", "standby") or not f["ready"] or f["attempted"] < 100 or not f["stable"]:
        return None
    if f["route"] == "standby":
        if f["primaryhealthy"] and not f["standbyhealthy"]:
            return "payment", "switch_upstream", 0, f["route_version"]
        return None
    if not f["primaryhealthy"]:
        if f["primary"] == 0 and f["failed"] and not f["maintenance"]:
            return "payment", "restore_payment_capacity", 1, f["primary_version"]
        if f["primary"] == 1 and f["standbyhealthy"] and f["standby"] == 1 and f["p95_ms"] > 800:
            return "payment", "switch_upstream", 1, f["route_version"]
    elif (f["cpu_percent"] > 75 and f["memory"] <= 75 and f["probe"]
          and f["failed"] * 100 <= f["attempted"] and 1 <= f["capacity"] < 3
          and f["primary"] == 1 and f["standbyhealthy"]):
        return "checkout", "set_replicas", f["capacity"] + 1, f["checkout_version"]
    return None


def digest(incident, proposal, expires, versions):
    """Bind route approval and conditional restoration to the original evidence."""
    payload = [incident, "sale-v1", proposal, expires, versions, "restore-if-standby-fails"]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def versions(f):
    """Pin every service and the observed route across human review."""
    return [f[k] for k in ("checkout_version", "primary_version", "standby_version", "route_version")]


def matches(p, facts):
    """Validate a model response against the deterministic action boundary."""
    return candidate(facts) == (p.target, p.action, p.desired, p.generation)


def advance(incident, state, facts, now, provider, mode):
    """Consume one closed UTC minute, returning a durable next state before dispatch."""
    s = dict(state)
    if s["status"] in ("RESOLVED", "ESCALATED", "STOPPED", "INTENT"):
        return s
    if now >= s["deadline"] or s.get("reads", 0) >= OBJECTIVE.max_reads:
        return s | dict(status="ESCALATED", reason="budget")
    if s["status"] == "APPROVAL" and (now >= s["expires"] or s.get("approval_decision") == "reject"):
        return s | dict(status="ESCALATED", reason="approval_denied_or_expired")
    s["reads"] = s.get("reads", 0) + 1
    if facts and not facts["ready"]:
        s["awaiting_readiness"] = True
    if not facts or not facts["ready"] or facts["attempted"] < 100:
        return s | dict(passes=0, reason="insufficient_evidence")
    if s.pop("awaiting_readiness", False):
        s["after"] = (now // 60 + 1) * 60
    at = facts["at"]
    if at <= s.get("last", 0) or at < s.get("after", 0):
        return s
    previous = s.get("last")
    s["last"] = at
    rule = candidate(facts)
    obs = Observation(id=f"obs-{at}", at=at, value=facts["p95_ms"], unit="ms",
        generation=rule[3] if rule else facts["checkout_version"], capacity=facts["capacity"],
        attempted=facts["attempted"], failed=facts["failed"], probe=facts["probe"],
        cpu_percent=facts["cpu_percent"], dependency="healthy" if facts["primaryhealthy"]
        else ("unavailable" if not facts["primary"] else "degraded"))
    s["evidence"] = obs.model_dump(mode="json")
    s["passes"] = Runner.verify(OBJECTIVE, obs, previous, s.get("passes", 0))
    if s["passes"]:
        if s["status"] == "APPROVAL":
            s.pop("approval_digest", None)
        s["status"] = "RESOLVED" if s["passes"] >= OBJECTIVE.windows else "VERIFY"
        s["reason"] = "verified" if s.get("changes") else "natural_recovery"
        return s
    s["passes"] = 0
    if s.get("changes", 0) >= 2:
        return s | dict(status="ESCALATED", reason="change_limit")
    if s["status"] == "APPROVAL":
        if not matches(Proposal.model_validate_json(json.dumps(s["proposal"])), facts) or versions(facts) != s["versions"]:
            return s | dict(status="ESCALATED", reason="drift")
        if s.get("approval_decision") == "approve" and s.get("approval_actor"):
            s["status"] = "INTENT"
        return s
    if not rule:
        return s | dict(reason="no_safe_change")
    if rule[2] == 0:
        if not s.get("restore_version") == rule[3] or now >= s["expires"]:
            return s | dict(status="ESCALATED", reason="restore_not_authorized")
        p = Proposal(target="payment", action="switch_upstream", desired=0,
                     generation=rule[3], evidence_ids=(obs.id,), reason="compensation")
    else:
        if s.get("turns", 0) >= OBJECTIVE.max_turns:
            return s | dict(status="ESCALATED", reason="turn_limit")
        s["turns"] = s.get("turns", 0) + 1
        try:
            p = provider.decide(DecisionContext(evidence_ids=(obs.id,), observations=(obs,), history=tuple(s.get("history", []))),
                frozenset(("read_checkout", rule[1])), time.monotonic() + min(15, s["deadline"] - now))
        except Exception as exc:
            # Never persist provider messages, request headers or raw responses.
            code = getattr(exc, "status_code", None)
            if type(code) is int and 400 <= code < 600:
                s["provider_http_status"] = code
            return s | dict(status="ESCALATED", reason="provider_failure")
        if isinstance(p, ReadRequest):
            return s | dict(reason="read_next_window")
        if not matches(p, facts) or p.evidence_ids != (obs.id,):
            return s | dict(status="ESCALATED", reason="policy_denied")
    s.update(proposal=p.model_dump(mode="json"), versions=versions(facts), reason=p.reason)
    if mode != "execute":
        return s | dict(status="ESCALATED", reason="proposal_only" if mode == "observe" else "dry_run_allowed")
    if p.desired:
        s["expires"] = min(s["deadline"], now + (360 if p.action == "switch_upstream" else 55))
    s["action_id"] = digest(incident, s["proposal"], s["expires"], s["versions"])
    if p.action == "switch_upstream" and p.desired:
        if s.get("changes") or s.get("approval_digest"):
            return s | dict(status="ESCALATED", reason="reserve_compensation")
        return s | dict(status="APPROVAL", approval_digest=s["action_id"])
    return s | dict(status="INTENT")


def result(state, outcome, now):
    """Freeze uncertain outcomes, or wait for fresh full windows before replanning."""
    if outcome != "applied":
        return state | dict(status="ESCALATED", reason="uncertain_effect")
    s = state | dict(status="VERIFY", changes=state.get("changes", 0) + 1,
                     after=(now // 60 + 1) * 60, reason="applied")
    if s["proposal"]["action"] == "switch_upstream" and s["proposal"]["desired"]:
        s["original_action"] = s["action_id"]
        s["restore_version"] = s["proposal"]["generation"] + 1
    return s
