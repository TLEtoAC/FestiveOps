"""Observability | Offline checks for the driver guardrails and customer metric semantics."""

from datetime import UTC
from unittest.mock import Mock

import pytest

from lab.load.metrics import Config, Window, baseline_healthy, checkout

_URL = "http://internal-demo-123456789.ap-south-1.elb.amazonaws.com"
_ENV = dict(CHECKOUT_URL=_URL, METRIC_NAMESPACE="Test/Lab", LAB_ID="lab-1",
            USERS="10", SPAWN_RATE="1.5", RUN_SECONDS="240")


@pytest.mark.parametrize("bad", [
    {"CHECKOUT_URL": _URL + ".example.org"},
    {"CHECKOUT_URL": _URL + "@example.org"},
    {"CHECKOUT_URL": _URL.replace("internal-", "")},
    {"CHECKOUT_URL": _URL + "/external"},
    {"USERS": "0"}, {"SPAWN_RATE": "nan"}, {"RUN_SECONDS": "3601"},
    {"METRIC_NAMESPACE": "AWS/EC2"},
])
def test_target_guard(bad):
    """Reject unsafe overrides before the first POST or API call."""
    with pytest.raises(ValueError):
        Config.parse(_ENV | bad)


def test_transport():
    """Count redirects, HTTP errors and transport failures, keeping probe requests separate."""
    config = Config.parse(_ENV)
    client = Mock()
    client.post.side_effect = [Mock(status_code=c) for c in (200, 302, 500, 0)] + [TimeoutError()]
    window = Window(probe=True)
    for _ in range(5):
        window.record(checkout(client, config.url))
    calls = client.post.call_args_list
    assert len({call.kwargs["headers"]["Idempotency-Key"] for call in calls}) == 5
    assert all(call.args == (_URL + "/checkout",) and not call.kwargs["allow_redirects"]
               for call in calls)
    data = window.data(120, config.lab)
    assert all(item["Timestamp"].tzinfo == UTC and item["Timestamp"].timestamp() == 120
               and item["Dimensions"] == [{"Name": "LabId", "Value": config.lab}]
               and item["Unit"] == "Count" for item in data)
    assert {item["MetricName"]: item["Value"] for item in data} == {
        "Attempted": 5, "Completed": 1, "Failed": 4, "Heartbeat": 1, "ProbeSuccess": 1,
    }


def test_zero_and_missing():
    """Require explicit zeros while preserving missing probe samples and UTC alignment."""
    window = Window()
    zero = {item["MetricName"]: item["Value"] for item in window.data(60, "lab")}
    assert zero == {"Attempted": 0, "Completed": 0, "Failed": 0, "Heartbeat": 1}
    window.probe = False
    assert {item["MetricName"]: item["Value"] for item in window.data(60, "lab")}["ProbeSuccess"] == 0
    with pytest.raises(ValueError):
        window.data(61, "lab")


def test_baseline():
    """Suppress empty or degraded baseline runs and keep customer latency units explicit."""
    window = Window(probe=True, probe_ms=175)
    assert not window.healthy()
    window.completed = 99
    assert not window.healthy()
    window.record(True)
    assert window.healthy()
    sample = window.data(120, "lab")[-1]
    assert sample["MetricName"] == "ProbeLatency" and sample["Unit"] == "Milliseconds"
    window.record(False)
    assert not window.healthy()


def test_baseline_coverage():
    """Reject short, missing, duplicate or unaligned minutes even with healthy samples."""
    samples = [(minute, Window(completed=100, probe=True)) for minute in (60, 120, 180, 240)]
    assert baseline_healthy(0, 240, samples[:3])
    assert baseline_healthy(0, 300, samples)
    assert not baseline_healthy(0, 180, samples[:2])
    assert not baseline_healthy(0, 300, samples[1:])
    assert not baseline_healthy(0, 300, samples[:2] + samples[3:])
    assert not baseline_healthy(0, 300, samples[:2] + samples[:2])
    assert not baseline_healthy(1, 241, [(t + 1, w) for t, w in samples[:3]])


@pytest.mark.parametrize("bad", [Window(99, probe=True), Window(100, failed=1, probe=True),
                                 Window(100, probe=False), Window(100)])
def test_baseline_rejects_bad_minute(bad):
    """A good three-minute prefix cannot hide degraded trailing traffic."""
    samples = [(minute, Window(completed=100, probe=True)) for minute in (60, 120, 180)]
    assert not baseline_healthy(0, 300, samples + [(240, bad)])
