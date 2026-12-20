"""Phase 7 | Worker loop connecting SQS intake, Runner, LLM, observer and actuator."""

import argparse
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime

from festiveops.adapters.dynamo_intake import DynamoIntake
from festiveops.core.contracts import Objective, Proposal, State
from festiveops.core.ports import Actuator, Clock, DecisionProvider, Observer, StateStore
from festiveops.core.runner import Runner
from festiveops.intake import consume_once

MODES = ("observe", "dry_run", "execute")


class _ObserveOnlyActuator:
    """Prevent infrastructure mutations in observe and dry_run modes."""

    def __init__(self):
        self.recorded: list[Proposal] = []

    def apply(self, proposal: Proposal) -> None:
        """Record the validated proposal without calling an external actuator."""
        self.recorded.append(proposal)


def poll_once(sqs, queue_url: str, intake: DynamoIntake, account: str, registry: dict[str, str]) -> str:
    """Consume one SQS alarm message into DynamoIntake before acknowledging it."""
    return consume_once(sqs, queue_url, intake, account, registry)


def process_incident(
    incident_id: str,
    *,
    intake: DynamoIntake,
    objective: Objective,
    clock: Clock,
    observer: Observer,
    actuator: Actuator,
    provider: DecisionProvider,
    store_factory: Callable[[str, State], StateStore],
    mode: str = "observe",
) -> dict:
    """Advance one persisted incident to RESOLVED, ESCALATED or STOPPED."""
    if mode not in MODES:
        raise ValueError(f"Unsupported worker mode: {mode}")
    meta = intake.get_incident(incident_id)
    if meta is None:
        raise KeyError(incident_id)
    if meta.get("stopped_at"):
        return {
            "incident_id": incident_id,
            "status": "STOPPED",
            "mode": mode,
            "turns": 0,
            "reads": 0,
            "changes": 0,
            "passes": 0,
            "timeline": [],
        }

    initial = State(deadline=clock.now + objective.deadline_seconds)
    store = store_factory(incident_id, initial)
    safe_actuator: Actuator = actuator if mode == "execute" else _ObserveOnlyActuator()
    runner = Runner(
        objective=objective,
        clock=clock,
        observer=observer,
        actuator=safe_actuator,
        provider=provider,
        store=store,
    )

    while store.state.status not in ("RESOLVED", "ESCALATED"):
        latest_meta = intake.get_incident(incident_id)
        if latest_meta and latest_meta.get("stopped_at"):
            return {
                "incident_id": incident_id,
                "status": "STOPPED",
                "mode": mode,
                "turns": store.state.turns,
                "reads": store.state.reads,
                "changes": store.state.changes,
                "passes": store.state.passes,
                "timeline": [asdict(ev) for ev in store.events],
            }
        runner.advance()

    final = store.state
    return {
        "incident_id": incident_id,
        "status": final.status,
        "mode": mode,
        "turns": final.turns,
        "reads": final.reads,
        "changes": final.changes,
        "passes": final.passes,
        "timeline": [asdict(ev) for ev in store.events],
    }


def main() -> None:
    """CLI entrypoint for inspecting due DynamoIntake work items."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tick", action="store_true", help="Process one configured scheduled invocation")
    parser.add_argument("--table", required=False, help="DynamoDB incidents table name")
    args = parser.parse_args()
    if args.tick:
        import time
        from types import SimpleNamespace
        from .runtime import scheduled
        end = time.monotonic() + 55
        scheduled({}, SimpleNamespace(get_remaining_time_in_millis=lambda: (end - time.monotonic()) * 1000))
        return
    if not args.table:
        parser.error("Specify --table or --tick")
    import boto3

    intake = DynamoIntake(boto3.client("dynamodb"), args.table)
    due = intake.due(datetime.now(UTC))
    print(f"due_work={len(due)}")


if __name__ == "__main__":
    main()
