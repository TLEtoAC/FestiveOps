"""Core | Validate the replay decisions and objectives at the provider boundary."""

from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, NonNegativeInt, PositiveInt

Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")]
Reasoning = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00-\x1F\x7F]+$",
)]


class ReadRequest(BaseModel):
    """One request for a scoped read. Construction alone never dispatches a tool."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    schema_version: Literal[1] = 1
    kind: Literal["read"] = "read"
    tool: Identifier
    evidence_ids: tuple[Identifier, ...]
    reasoning: Reasoning | None = None


class Record(BaseModel):
    """Immutable, strictly typed replay data with a version for future migrations."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    schema_version: Literal[1] = 1


class Proposal(Record):
    """Request one absolute desired state change, citing observed facts."""

    kind: Literal["propose"] = "propose"
    target: Identifier
    action: Identifier
    desired: int
    generation: NonNegativeInt
    evidence_ids: tuple[Identifier, ...]
    reason: Identifier
    reasoning: Reasoning | None = None


class Observation(Record):
    """One measured objective and capacity snapshot at a virtual second."""

    id: Identifier
    at: NonNegativeInt
    value: NonNegativeInt
    capacity: NonNegativeInt
    generation: NonNegativeInt
    unit: Identifier
    attempted: NonNegativeInt | None = None
    failed: NonNegativeInt | None = None
    cpu_percent: float | None = None
    probe: bool | None = None
    dependency: Identifier | None = None


class Objective(Record):
    """Manifest-specified safe bounds and strict upper objective threshold."""

    target: Identifier
    read: Identifier
    action: Identifier
    unit: Identifier
    below: PositiveInt
    windows: PositiveInt
    window_seconds: PositiveInt
    max_capacity: PositiveInt
    deadline_seconds: PositiveInt
    max_reads: PositiveInt
    max_turns: PositiveInt
    max_changes: PositiveInt


class DecisionContext(BaseModel):
    """Scoped evidence and typed measurements for one turn."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    evidence_ids: tuple[Identifier, ...]
    observations: tuple[Observation, ...] = ()
    history: tuple[Identifier, ...] = ()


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
