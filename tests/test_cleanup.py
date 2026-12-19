"""Phase 3 | Verify timer ordering and deletion scope without starting or deleting a lab."""

import json
from datetime import UTC, datetime, timedelta, timezone

import pytest
from aws_cdk import Environment

from infra.sale import settings, synthesize


def _render(path, expires):
    synthesize(settings(), path, "tester", expires, Environment(account="123456789012", region="ap-south-1"),
               zones=("ap-south-1a", "ap-south-1b"))


def test_expiry_schedule(tmp_path):
    """A failed timer must block creation and deletion must remove the timer last."""
    expiry = (datetime.now(UTC) + timedelta(hours=1)).replace(microsecond=123456)
    _render(tmp_path, expiry.astimezone(timezone(timedelta(hours=5, minutes=30))).isoformat())
    resources = json.loads((tmp_path / "FestiveOps-Sale.template.json").read_text())["Resources"]
    timer = resources.pop("SaleExpiry")
    assert timer["Type"] == "AWS::Scheduler::Schedule" and not timer.get("DependsOn")
    assert all("SaleExpiry" in r.get("DependsOn", []) for r in resources.values())
    props = timer["Properties"]
    assert props["StartDate"] == (expiry + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    assert props["State"] == "ENABLED" and props["ScheduleExpression"] == "rate(5 minutes)"
    assert props["GroupName"] == "festiveops-sale-cleanup" and props["Name"] == "expire-sale"
    target = props["Target"]
    assert target["Input"] == {"Fn::Sub": '{"StackName":"${AWS::StackId}"}'}
    assert target["Arn"] == "arn:aws:scheduler:::aws-sdk:cloudformation:deleteStack"
    assert target["RoleArn"]["Fn::Sub"].endswith(":role/FestiveOpsExpiry-ap-south-1")
    tags = json.loads((tmp_path / "manifest.json").read_text())["artifacts"]["FestiveOps-Sale"]["properties"]["tags"]
    assert tags["Expires"] == props["StartDate"] and tags["AutoCleanup"] == "enabled"


@pytest.mark.parametrize("hours", [-1, 5, None])
def test_unsafe_deadline(tmp_path, hours):
    """Reject expired, excessive and timezone-naive teardown times before synthesis."""
    expiry = datetime.now(UTC) + timedelta(hours=hours or 1)
    if hours is None:
        expiry = expiry.replace(tzinfo=None)
    with pytest.raises(ValueError, match="expiry"):
        _render(tmp_path, expiry.isoformat())
