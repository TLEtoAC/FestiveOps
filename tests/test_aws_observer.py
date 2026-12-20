"""Phase 5 | Verify AWS observer unit conversion, missing-data rejection and log redaction."""

from festiveops.adapters.aws_observer import generation
from datetime import UTC, datetime

import pytest

from festiveops.adapters.aws_observer import (
    AwsSaleObserver,
    read_checkout_metrics,
    read_ecs_service,
    read_recent_logs,
)


class _FakeCW:
    def __init__(self, results):
        self.results = results

    def get_metric_data(self, **_kwargs):
        """Return synthetic CloudWatch metric results."""
        return {"MetricDataResults": self.results}


class _FakeECS:
    def __init__(self, services):
        self.services = services

    def describe_services(self, **_kwargs):
        """Return synthetic ECS service descriptions."""
        return {"services": self.services}


class _FakeLogs:
    def __init__(self, events):
        self.events = events

    def filter_log_events(self, **_kwargs):
        """Return synthetic CloudWatch log events."""
        return {"events": self.events}


def test_aws_observer_converts_p95_and_reads_ecs():
    """Convert ALB TargetResponseTime seconds to ms and attach ECS capacity."""
    cw = _FakeCW([
        {"Id": "attempted", "Values": [240]},
        {"Id": "failed", "Values": [1]},
        {"Id": "completed", "Values": [239]},
        {"Id": "heartbeat", "Values": [1]},
        {"Id": "probesuccess", "Values": [1]},
        {"Id": "p95", "Values": [0.812]},
        {"Id": "cpu", "Values": [78.5]},
    ])
    ecs = _FakeECS([{
        "serviceName": "checkout",
        "desiredCount": 1,
        "runningCount": 1,
        "pendingCount": 0,
        "deployments": [{"id": "d1"}],
        "taskDefinition": "arn:aws:ecs:ap-south-1:123456789012:task-definition/checkout:3",
    }])
    obs = AwsSaleObserver(
        cw,
        ecs,
        alb_dimension="app/sale/123",
        cluster="sale-cluster",
        service="checkout",
        origin_utc=datetime(2026, 12, 20, 10, 0, tzinfo=UTC),
    )
    sample = obs.read("read_checkout", 60, "obs-1")
    assert (sample.id, sample.at, sample.value, sample.capacity, sample.generation, sample.unit) == (
        "obs-1", 60, 812, 1, generation(ecs.services[0]), "ms"
    )
    assert read_ecs_service(ecs, "sale-cluster", "checkout")["desired"] == 1


def test_aws_observer_rejects_missing_datapoints():
    """Missing CloudWatch samples must raise ValueError rather than returning zero."""
    cw = _FakeCW([
        {"Id": "attempted", "Values": [120]},
        {"Id": "failed", "Values": []},
        {"Id": "p95", "Values": [0.2]},
        {"Id": "cpu", "Values": [25.0]},
    ])
    with pytest.raises(ValueError, match="failed"):
        read_checkout_metrics(cw, "ns", "alb", "cl", "svc", datetime(2026, 12, 20, 10, 0, tzinfo=UTC))


def test_log_redaction_strips_secrets_and_arns():
    """Sanitize ARNs, account IDs, access keys and bearer tokens from log messages."""
    logs = _FakeLogs([
        {
            "timestamp": 1000,
            "message": "err account 123456789012 key AKIAIOSFODNN7EXAMPLE Bearer secret.tok arn:aws:ecs:ap-south-1:123456789012:task/x",
        }
    ])
    rows = read_recent_logs(logs, "/ecs/sale", 0, 2000, limit=10)
    assert len(rows) == 1
    msg = rows[0]["message"]
    assert "123456789012" not in msg
    assert "AKIAIOSFODNN7EXAMPLE" not in msg
    assert "secret.tok" not in msg
    assert msg.count("[redacted]") >= 4
