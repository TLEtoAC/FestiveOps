"""Core | Advance a single-owner replay through bounded, versioned transitions."""

from dataclasses import dataclass, replace
from typing import Literal

from .contracts import DecisionContext, Objective, Observation, Proposal, ReadRequest
from .policy import evaluate
from .ports import Actuator, Clock, DecisionProvider, Observer
from .verification import streak


@dataclass(frozen=True)
class State:
    """One immutable checkpoint. Timestamps and deadlines use virtual seconds."""

    deadline: int
    version: int = 0
    status: Literal["DECIDE", "VERIFY", "RESOLVED", "ESCALATED"] = "DECIDE"
    turns: int = 0
    reads: int = 0
    changes: int = 0
    passes: int = 0
    observations: tuple[Observation, ...] = ()


@dataclass(frozen=True)
class Event:
    """One audit entry attached to a checkpoint version."""

    version: int
    at: int
    result: str
    status: str
    proposal: Proposal | None = None
    observation: Observation | None = None


class MemoryStore:
    """Single incident owned by one synchronous runner. No durability or worker sharing."""

    def __init__(self, state: State):
        self.state = state
        self.events: tuple[Event, ...] = ()

    def commit(self, expected: int, state: State, event: Event) -> State:
        """Append and replace together in one owner thread. Reject stale versions."""
        if expected != self.state.version or state.version != expected + 1 or event.version != state.version:
            raise ValueError("stale checkpoint")
        self.state, self.events = state, (*self.events, event)
        return state


@dataclass
class Runner:
    """One provider, clock and isolated pair of in-memory ports per replay."""

    objective: Objective
    clock: Clock
    observer: Observer
    actuator: Actuator
    provider: DecisionProvider
    store: MemoryStore

    def advance(self) -> State:
        """Perform one bounded transition, committing failures without retrying changes.

        Invoke serially. Completed incidents are inert. A store conflict propagates
        to the caller because this replay has no external effect reconciliation.
        """
        obj, state = self.objective, self.store.state
        if state.status in ("RESOLVED", "ESCALATED"):
            return state
        next_state = replace(state, version=state.version + 1)
        proposal = sample = None

        def _finish(result, status="ESCALATED", **updates):
            checkpoint = replace(next_state, status=status, **updates)
            event = Event(checkpoint.version, self.clock.now, result, status, proposal, sample)
            return self.store.commit(state.version, checkpoint, event)

        if self.clock.now >= state.deadline:
            return _finish("deadline")
        verifying = state.status == "VERIFY"
        if not verifying:
            if state.turns >= obj.max_turns:
                return _finish("turn_budget")
            next_state = replace(next_state, turns=state.turns + 1)
            ids = tuple(s.id for s in state.observations)
            context = DecisionContext(evidence_ids=ids, observations=state.observations)
            try:
                decision = self.provider.decide(context, frozenset((obj.read, obj.action)), state.deadline)
            except Exception:
                return _finish("provider_failure")
            if self.clock.now >= state.deadline:
                return _finish("deadline")
            if isinstance(decision, Proposal):
                proposal = decision
                rule = evaluate(obj, proposal, state.observations, self.clock.now)
                if rule != "allow_increment":
                    return _finish(rule)
                if state.changes >= obj.max_changes:
                    return _finish("change_budget")
                next_state = replace(next_state, changes=state.changes + 1)
                try:
                    self.actuator.apply(proposal)
                except Exception:
                    return _finish("actuator_failure")
                return _finish(rule, "VERIFY")
            if (not isinstance(decision, ReadRequest) or decision.tool != obj.read
                    or not set(decision.evidence_ids) <= set(ids)):
                return _finish("deny_read")
        if state.reads >= obj.max_reads:
            return _finish("read_budget")
        if verifying:
            if self.clock.now + obj.window_seconds > state.deadline:
                return _finish("insufficient_time")
            self.clock.advance(obj.window_seconds)
        next_state = replace(next_state, reads=state.reads + 1)
        evidence_id = f"obs-{next_state.reads}"
        try:
            sample = self.observer.read(obj.read, self.clock.now, evidence_id)
        except Exception:
            return _finish("observation_failure")
        if (not isinstance(sample, Observation) or sample.id != evidence_id
                or sample.value < 0 or sample.at != self.clock.now or sample.unit != obj.unit):
            sample = None
            return _finish("invalid_observation")
        next_state = replace(next_state, observations=(*state.observations, sample))
        if not verifying:
            return _finish("observed", "VERIFY" if sample.value < obj.below else "DECIDE")
        count = streak(obj, state.observations[-1], sample, state.passes)
        if count >= obj.windows:
            return _finish("objective_met", "RESOLVED", passes=count)
        if self.clock.now >= state.deadline:
            return _finish("deadline", passes=count)
        return _finish("sampled", "VERIFY", passes=count)
