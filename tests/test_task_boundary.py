"""Evaluation | Verify live IAM boundaries without connecting to AWS."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from aws_cdk import Environment

from infra.sale import settings, synthesize


@pytest.mark.parametrize("live", [True, False])
def test_task_boundary(tmp_path, live):
    """Bind all task and execution roles to the bootstrap boundary only for a live target."""
    cfg = settings()
    env = Environment(account="123456789012", region="ap-south-1") if live else None
    zones = ("ap-south-1b", "ap-south-1c") if live else ()
    synthesize(cfg, tmp_path, "test", (datetime.now(UTC) + timedelta(hours=1)).isoformat(), env, zones=zones)
    template = json.loads((tmp_path / f"{cfg.stack}.template.json").read_text())
    if live:
        assert not json.loads((tmp_path / "manifest.json").read_text()).get("missing")
        assert sorted(v["Properties"]["AvailabilityZone"] for v in template["Resources"].values()
                      if v["Type"] == "AWS::EC2::Subnet") == list(zones)
    roles = [v["Properties"] for v in template["Resources"].values() if v["Type"] == "AWS::IAM::Role"]
    assert len(roles) == 10
    expected = {"Fn::Sub": "arn:aws:iam::${AWS::AccountId}:policy/FestiveOpsTaskBoundary-ap-south-1"}
    for role in roles:
        assert role.get("PermissionsBoundary") == (expected if live else None)
