"""Phase 6 | Use calibration evidence for a side-effect-free policy preview."""

import json
from pathlib import Path

import pytest

from festiveops.adapters.sale_policy import preview


@pytest.fixture
def evidence():
    """Use exactly the CloudWatch export from the second deployment."""
    return json.loads(Path("docs/branches/faults-20261220.json").read_text())


def test_dry_run(evidence):
    """Only propose one extra replica under measured saturation."""
    result = preview(evidence, "03:52")
    assert result["proposed"] == 2 and not result["executed"]
    assert preview(evidence, "03:52", desired=4)["decision"] == "hold"
    assert preview(evidence, "04:05")["decision"] == "hold"


@pytest.mark.parametrize("key", ["checkout", "primary", "standby"])
def test_headroom(evidence, key):
    """Block changes on missing or high resource utilization."""
    values = evidence["capacity"]["maxByMinute"][key]
    values["03:52"] = 95
    assert preview(evidence, "03:52")["decision"] == "hold"
    del values["03:52"]
    assert preview(evidence, "03:52")["decision"] == "hold"


def test_rolling_deployment(evidence):
    """Never suggest scaling an unstable service or an unknown generation."""
    checkout = evidence["capacity"]["serviceStatus"]["Checkout"]
    checkout[4] = "2026-12-20T03:51:41+00:00"
    assert preview(evidence, "03:52")["decision"] == "hold"
    checkout[3] = 2
    assert preview(evidence, "03:53")["decision"] == "hold"
