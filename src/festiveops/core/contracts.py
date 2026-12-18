"""Core | Validate the read-only slice of a decision turn at the provider boundary."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")]


class DecisionContext(BaseModel):
    """Caller-supplied references available for one turn, without raw observations."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    evidence_ids: tuple[Identifier, ...]


class ReadRequest(BaseModel):
    """One request for a scoped read. Construction alone never dispatches a tool."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    schema_version: Literal[1] = 1
    kind: Literal["read"] = "read"
    tool: Identifier
    evidence_ids: tuple[Identifier, ...]
