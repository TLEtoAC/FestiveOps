"""Phase 7 | End-to-end closed-loop worker tests across SQS, DynamoDB, LLM and actuator."""

import json
from festiveops.adapters.aws_observer import generation
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from festiveops.adapters.aws_actuator import AwsSaleActuator
from festiveops.adapters.aws_observer import AwsSaleObserver
from festiveops.adapters.dynamo_intake import DynamoIntake, incident_id
from festiveops.adapters.llm.provider import StrandsDecisionProvider
from festiveops.adapters.simulator import Clock
from festiveops.adapters.sqlite_runner_store import SqliteRunnerStore
from festiveops.core.contracts import Objective
from festiveops.worker import poll_once, process_incident
from tests.test_actuator import _FakeDDB as _ActuatorDDB
from tests.test_actuator import _FakeECS as _ActuatorECS
from tests.test_api import _ApiTable

_ENV = {"LLM_PROVIDER": "gemini", "LLM_MODEL": "gemini-2.5-flash", "GEMINI_API_KEY": "test-key"}
_ACCOUNT = "123456789012"
_ALARM_NAME = "FestiveOps-Sale-LatencyAlarm"
_ALARM_ARN = f"arn:aws:cloudwatch:ap-south-1:{_ACCOUNT}:alarm:{_ALARM_NAME}"


class _FakeSQS:
    def __init__(self, messages):
        self.messages = list(messages)
        self.deleted = []

    def receive_message(self, **_kwargs):
        """Pop one queued EventBridge alarm message."""
        if not self.messages:
            return {}
        return {"Messages": [self.messages.pop(0)]}

    def delete_message(self, **kwargs):
        """Record deleted receipt handle."""
        self.deleted.append(kwargs["ReceiptHandle"])


class _DynamicCW:
    def __init__(self, ecs):
        self.ecs = ecs

    def get_metric_data(self, **_kwargs):
        """Return breached latency at 1 replica and healthy latency at 2 replicas."""
        desired = self.ecs.services["checkout-svc"]["desiredCount"]
        p95 = 1.45 if desired < 2 else 0.42
        cpu = 84.0 if desired < 2 else 45.0
        return {
            "MetricDataResults": [
                {"Id": "attempted", "Values": [240]},
                {"Id": "failed", "Values": [0]},
                {"Id": "completed", "Values": [240]},
                {"Id": "heartbeat", "Values": [1]},
                {"Id": "probesuccess", "Values": [1]},
                {"Id": "p95", "Values": [p95]},
                {"Id": "cpu", "Values": [cpu]},
            ]
        }


def _scripted_bind():
    turns = iter([
        json.dumps({"schema_version": 1, "kind": "read", "tool": "read_checkout", "evidence_ids": [],
                    "reasoning": "No observation yet; read checkout metrics."}),
        json.dumps({
            "schema_version": 1,
            "kind": "propose",
            "target": "checkout",
            "action": "set_replicas",
            "desired": 2,
            "generation": generation({"deployments": [{"id": "d1"}], "desiredCount": 1}),
            "evidence_ids": ["obs-1"],
            "reason": "cpu_saturation",
            "reasoning": "p95 latency is 1450 ms with CPU at 84% on one replica; scale to two.",
        }),
    ])

    class _Model:
        async def stream(self, _messages):
            """Yield the next scripted JSON decision."""
            yield {"contentBlockDelta": {"delta": {"text": next(turns)}}}
            yield {"messageStop": {"stopReason": "end_turn"}}

    @asynccontextmanager
    async def _ctx(_settings):
        yield _Model()

    return _ctx


def _objective() -> Objective:
    return Objective(
        target="checkout",
        read="read_checkout",
        action="set_replicas",
        unit="ms",
        below=800,
        windows=3,
        window_seconds=60,
        max_capacity=3,
        deadline_seconds=900,
        max_reads=20,
        max_turns=12,
        max_changes=2,
    )


def _alarm_message(delivery_id: str = "evt-1") -> dict:
    body = {
        "id": delivery_id,
        "source": "aws.cloudwatch",
        "detail-type": "CloudWatch Alarm State Change",
        "account": _ACCOUNT,
        "region": "ap-south-1",
        "resources": [_ALARM_ARN],
        "detail": {
            "alarmName": _ALARM_NAME,
            "state": {"value": "ALARM", "timestamp": "2026-12-20T10:00:00+00:00"},
        },
    }
    return {"ReceiptHandle": "rh-1", "Body": json.dumps(body)}


def test_worker_closed_loop_executes_scales_and_resolves(tmp_path):
    """Drive SQS -> DynamoIntake -> Gemini -> AwsSaleObserver -> AwsSaleActuator -> RESOLVED."""
    intake_table = _ApiTable()
    intake = DynamoIntake(intake_table, "FestiveOps-Intake-Incidents")
    sqs = _FakeSQS([_alarm_message()])

    outcome = poll_once(sqs, "https://sqs.example/alerts", intake, _ACCOUNT, {_ALARM_ARN: "checkout"})
    assert outcome == "opened" and sqs.deleted == ["rh-1"]

    inc = incident_id(_ALARM_ARN, datetime(2026, 12, 20, 10, 0, tzinfo=UTC))
    ecs = _ActuatorECS({
        "checkout-svc": {"serviceName": "checkout-svc", "desiredCount": 1, "runningCount": 1, "deployments": [{"id": "d1"}]},
    })
    cw = _DynamicCW(ecs)
    observer = AwsSaleObserver(cw, ecs, alb_dimension="app/sale/1", cluster="sale-cluster", service="checkout-svc")
    actuator = AwsSaleActuator(
        ecs,
        _ActuatorDDB(),
        cluster="sale-cluster",
        services={"checkout": "checkout-svc"},
        receipts_table="receipts",
    )
    provider = StrandsDecisionProvider(_ENV, bind_fn=_scripted_bind(), monotonic_deadline=False)

    report = process_incident(
        inc,
        intake=intake,
        objective=_objective(),
        clock=Clock(),
        observer=observer,
        actuator=actuator,
        provider=provider,
        store_factory=lambda oid, init: SqliteRunnerStore(tmp_path / "worker.sqlite3", oid, init),
        mode="execute",
    )
    assert report["status"] == "RESOLVED"
    assert report["changes"] == 1
    assert report["passes"] == 3
    assert ecs.services["checkout-svc"]["desiredCount"] == 2


def test_worker_observe_mode_and_operator_stop(tmp_path):
    """Verify observe mode makes zero mutations and operator stop halts execution."""
    intake_table = _ApiTable()
    intake = DynamoIntake(intake_table, "FestiveOps-Intake-Incidents")
    sqs = _FakeSQS([_alarm_message("evt-obs")])
    poll_once(sqs, "https://sqs.example/alerts", intake, _ACCOUNT, {_ALARM_ARN: "checkout"})
    inc = incident_id(_ALARM_ARN, datetime(2026, 12, 20, 10, 0, tzinfo=UTC))

    ecs = _ActuatorECS({
        "checkout-svc": {"serviceName": "checkout-svc", "desiredCount": 1, "runningCount": 1, "deployments": [{"id": "d1"}]},
    })
    cw = _DynamicCW(ecs)
    observer = AwsSaleObserver(cw, ecs, alb_dimension="app/sale/1", cluster="sale-cluster", service="checkout-svc")
    actuator = AwsSaleActuator(
        ecs,
        _ActuatorDDB(),
        cluster="sale-cluster",
        services={"checkout": "checkout-svc"},
        receipts_table="receipts",
    )
    provider = StrandsDecisionProvider(_ENV, bind_fn=_scripted_bind(), monotonic_deadline=False)

    # Observe mode should never scale checkout even after proposal.
    obs_report = process_incident(
        inc,
        intake=intake,
        objective=_objective(),
        clock=Clock(),
        observer=observer,
        actuator=actuator,
        provider=provider,
        store_factory=lambda oid, init: SqliteRunnerStore(tmp_path / "obs.sqlite3", oid, init),
        mode="observe",
    )
    assert obs_report["status"] == "ESCALATED"
    assert ecs.services["checkout-svc"]["desiredCount"] == 1

    # Stopped incident halts immediately without advancing.
    intake.request_stop(inc, "arn:aws:iam::123456789012:user/operator", datetime(2026, 12, 20, 10, 1, tzinfo=UTC))
    stopped_report = process_incident(
        inc,
        intake=intake,
        objective=_objective(),
        clock=Clock(),
        observer=observer,
        actuator=actuator,
        provider=provider,
        store_factory=lambda oid, init: SqliteRunnerStore(tmp_path / "stop.sqlite3", oid, init),
        mode="execute",
    )
    assert stopped_report["status"] == "STOPPED" and stopped_report["turns"] == 0
