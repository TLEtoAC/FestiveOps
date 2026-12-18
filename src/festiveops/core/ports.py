"""Core | Separate provider selection from the read-only Phase 1 decision turn."""

from typing import Protocol

from .contracts import DecisionContext, ReadRequest


class DecisionProvider(Protocol):
    """A provider returns a request to the caller and has no dispatch authority."""

    def decide(
        self,
        context: DecisionContext,
        allowed_tools: frozenset[str],
        deadline: float,
    ) -> ReadRequest:
        """Return one permitted read citing only IDs from the supplied context.

        Use an absolute deadline in process-local monotonic seconds. Raise
        TimeoutError at expiry or ValueError for out-of-scope output. A live
        implementation may contact its provider but must never run the read.
        """
        ...
