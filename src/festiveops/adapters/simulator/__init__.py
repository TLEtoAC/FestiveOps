"""Simulator | Local virtual time, parcel observations and deterministic replay decisions."""

from dataclasses import dataclass
from math import isfinite
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, NonNegativeInt, PositiveInt

from festiveops.core.contracts import (
    DecisionContext,
    Identifier,
    Objective,
    Observation,
    Proposal,
    ReadRequest,
)


@dataclass
class Clock:
    """Single-runner virtual clock starting at second zero, never backed by wall time."""

    now: int = 0

    def advance(self, seconds: int) -> None:
        """Move forward once without sleeping. Reject negative or noninteger seconds."""
        if type(seconds) is not int or seconds < 0:
            raise ValueError("expected nonnegative whole seconds")
        self.now += seconds


class _Settings(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    target: Identifier
    unit: Identifier
    read: Identifier
    action: Identifier
    max_capacity: PositiveInt
    initial_workers: NonNegativeInt
    start_backlog: NonNegativeInt
    arrivals_per_second: NonNegativeInt
    parcels_per_worker_second: PositiveInt


class Parcel:
    """One in-memory queue per runner. Reads advance time and changes occur at that instant."""

    def __init__(self, settings: dict, frozen: bool):
        self._config = _Settings.model_validate(settings)
        self._workers = self._config.initial_workers
        if self._workers > self._config.max_capacity:
            raise ValueError("initial worker count exceeds capacity")
        self._backlog = self._config.start_backlog
        self._frozen = frozen
        self._at = 0
        self._generation = 0
        self._latest_id = None

    def read(self, tool: str, now: int, evidence_id: str) -> Observation:
        """Sample backlog in parcels at virtual second now, advancing only once per instant.

        Call serially before applying a change. Invalid tools, timestamps or evidence
        identifiers raise ValueError without advancing the queue.
        """
        config = self._config
        if tool != config.read or type(now) is not int or now < self._at:
            raise ValueError("unknown read or invalid virtual time")
        net = config.arrivals_per_second - self._workers * config.parcels_per_worker_second
        backlog = self._backlog
        if not self._frozen:
            backlog = max(0, backlog + net * (now - self._at))
        sample = Observation(
            id=evidence_id,
            at=now,
            value=backlog,
            capacity=self._workers,
            generation=self._generation,
            unit=config.unit,
        )
        self._at, self._backlog, self._latest_id = now, backlog, sample.id
        return sample

    def apply(self, proposal: Proposal) -> None:
        """Set one additional worker at the latest read, incrementing the generation.

        Call serially. Stale retries, unsupported scope and unsafe worker counts
        raise ValueError without changing the pool.
        """
        config = self._config
        if (
            proposal.target != config.target
            or proposal.action != config.action
            or self._latest_id not in proposal.evidence_ids
            or proposal.generation != self._generation
            or proposal.desired != self._workers + 1
            or proposal.desired > config.max_capacity
        ):
            raise ValueError("stale or out-of-scope worker change")
        self._workers = proposal.desired
        self._generation += 1


@dataclass(frozen=True)
class Replay:
    """Scripted parcel decisions with no access to the simulator, network or credentials."""

    objective: Objective
    mode: ClassVar[Literal["replay"]] = "replay"

    def decide(
        self,
        context: DecisionContext,
        allowed_tools: frozenset[str],
        deadline: float,
    ) -> ReadRequest | Proposal:
        """Request a read or propose one worker using the latest supplied evidence.

        The last sample anchors virtual seconds. Expired deadlines raise TimeoutError,
        missing permissions or evidence raise ValueError. No effects are executed.
        """
        latest = context.observations[-1] if context.observations else None
        if not isfinite(deadline) or deadline <= (latest.at if latest else 0):
            raise TimeoutError("parcel replay deadline exceeded")
        obj = self.objective
        if (obj.action if latest else obj.read) not in allowed_tools:
            raise ValueError("tool not allowed")
        if latest is None:
            return ReadRequest(tool=obj.read, evidence_ids=())
        if latest.id not in context.evidence_ids or latest.unit != obj.unit:
            raise ValueError("invalid parcel evidence")
        return Proposal(
            target=obj.target,
            action=obj.action,
            desired=latest.capacity + 1,
            generation=latest.generation,
            evidence_ids=(latest.id,),
            reason="reduce_backlog",
        )
