"""Core | Separate provider selection from the read-only Phase 1 decision turn."""

from typing import Protocol

from .contracts import DecisionContext, Event, Observation, Proposal, ReadRequest, State


class DecisionProvider(Protocol):
    """A provider returns a request to the caller and has no dispatch authority."""

    def decide(
        self,
        context: DecisionContext,
        allowed_tools: frozenset[str],
        deadline: float,
    ) -> ReadRequest | Proposal:
        """Return a read or proposal citing only IDs from the supplied context.

        Use an absolute deadline in process-local monotonic seconds. Raise
        TimeoutError at expiry or ValueError for out-of-scope output. A live
        implementation may contact its provider but must never run the read.
        """
        ...


class Clock(Protocol):
    """Monotonic virtual seconds for isolated replays."""

    now: int

    def advance(self, seconds: int) -> None:
        """Advance by nonnegative whole seconds without blocking."""
        ...


class Observer(Protocol):
    """Read an observation from a scoped target."""

    def read(self, tool: str, now: int, evidence_id: str) -> Observation:
        """Return a measurement at virtual second now or raise ValueError."""
        ...


class Actuator(Protocol):
    """In-memory change boundary for the offline engine."""

    def apply(self, proposal: Proposal) -> None:
        """Apply once after checking scope and generation or raise ValueError."""
        ...


class StateStore(Protocol):
    """Version-checked checkpoint and timeline store for a single incident."""

    @property
    def state(self) -> "State":
        """Return the latest persisted checkpoint."""
        ...

    @property
    def events(self) -> "tuple[Event, ...]":
        """Return the ordered audit timeline."""
        ...

    def commit(self, expected: int, state: "State", event: "Event") -> "State":
        """Atomically persist the next checkpoint and audit event or raise ValueError."""
        ...
