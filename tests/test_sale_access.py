"""Phase 3 | Verify Mumbai lookup and lab operator scope without AWS."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
from aws_cdk import Environment

from infra.operator import lookup_zones
from infra.sale import settings, synthesize


def test_lookup():
    """Use temporary lookup credentials and accept available standard zones only."""
    session = Mock(region_name="ap-south-1")
    sts, ec2 = Mock(), Mock()
    session.client.side_effect = lambda name, **kwargs: {"sts": sts, "ec2": ec2}[name]
    sts.assume_role.return_value = {"Credentials": dict(AccessKeyId="id", SecretAccessKey="secret",
                                                         SessionToken="token")}
    zone = dict(State="available", ZoneType="availability-zone", RegionName="ap-south-1")
    zones = [dict(zone, ZoneName="ap-south-1c"), dict(zone, ZoneName="ap-south-1b"),
             dict(zone, ZoneName="ap-south-1a", State="unavailable"),
             dict(zone, ZoneName="ap-south-1a", ZoneType="local-zone")]
    ec2.describe_availability_zones.return_value = {"AvailabilityZones": zones}
    assert lookup_zones(session, "123456789012") == ("ap-south-1b", "ap-south-1c")
    assert "lookup-role" in sts.assume_role.call_args.kwargs["RoleArn"]
    session.client.assert_called_with("ec2", aws_access_key_id="id", aws_secret_access_key="secret",
                                      aws_session_token="token")
    zones.pop(0)
    with pytest.raises(ValueError, match="Fewer than two"):
        lookup_zones(session, "123456789012")


@pytest.fixture(scope="module")
def resources(tmp_path_factory):
    """Synthesize a Mumbai assembly with a placeholder account and fixed zones."""
    tmp_path = tmp_path_factory.mktemp("sale-access")
    env = Environment(account="123456789012", region="ap-south-1")
    synthesize(settings(), tmp_path, "review", (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
               env, zones=("ap-south-1a", "ap-south-1b"))
    return json.loads((tmp_path / "FestiveOps-Sale.template.json").read_text())["Resources"]


def test_operator_policy_matches_assembly(resources):
    """Catch CDK naming changes before the permission template is used for a new lab."""
    policy = json.loads(Path("docs/sale-operator-policy.json").read_text())
    grants = {s["Action"]: s for s in policy["Statement"]}
    assert set(grants) == {"ecs:ListTasks", "ecs:DescribeTasks", "ecs:DescribeServices",
                           "ecs:RunTask", "ecs:UpdateService", "iam:PassRole",
                           "elasticloadbalancing:DescribeTargetHealth"}
    cluster, = [k for k,r in resources.items() if r["Type"] == "AWS::ECS::Cluster"]
    for action in ("ecs:ListTasks", "ecs:RunTask"):
        assert cluster in grants[action]["Condition"]["ArnLike"]["ecs:cluster"]
    driver, = [r for k,r in resources.items() if k.startswith("Driver") and r["Type"] == "AWS::ECS::TaskDefinition"]
    assert driver["Properties"]["Family"] in grants["ecs:RunTask"]["Resource"]
    for action, kind, prefixes in [("ecs:UpdateService", "Service", ("Checkout", "Primary")),
                                   ("iam:PassRole", "Role", ("Driver",))]:
        names = [k for k,r in resources.items() if r["Type"].endswith("::"+kind) and k.startswith(prefixes)]
        arns = grants[action]["Resource"]
        assert len(names) == len(arns) == 2
        assert all(any(name in arn for arn in arns) for name in names)


def test_monitoring_policy_matches_assembly(resources):
    """Limit six reads to generated sale names and regional metric queries."""
    alarms = [key for key, obj in resources.items() if obj["Type"] == "AWS::CloudWatch::Alarm"]
    assert len(alarms) == 3
    group, = [key for key, obj in resources.items() if obj["Type"] == "AWS::Logs::LogGroup"]
    for key in alarms:
        assert "AlarmName" not in resources[key]["Properties"]
    assert "LogGroupName" not in resources[group]["Properties"]

    stack = settings().stack
    alarm_arns = {f"arn:aws:cloudwatch:ap-south-1:ACCOUNT_ID:alarm:{stack}-{key}-*" for key in alarms}
    log_arn = f"arn:aws:logs:ap-south-1:ACCOUNT_ID:log-group:{stack}-{group}-*"
    grants = {}
    policy = json.loads(Path("docs/sale-monitoring-policy.json").read_text())
    for stmt in policy["Statement"]:
        assert stmt["Effect"] == "Allow"
        actions, arns = stmt["Action"], stmt["Resource"]
        for action in [actions] if isinstance(actions, str) else actions:
            assert action not in grants
            grants[action] = {arns} if isinstance(arns, str) else set(arns)
            if action == "cloudwatch:GetMetricData":
                assert stmt["Condition"] == {"StringEquals": {"aws:RequestedRegion": "ap-south-1"}}
    assert grants == {
        "cloudwatch:GetMetricData": {"*"},
        "cloudwatch:DescribeAlarms": alarm_arns,
        "cloudwatch:DescribeAlarmHistory": alarm_arns,
        "logs:DescribeLogStreams": {log_arn + ":*"},
        "logs:FilterLogEvents": {log_arn + ":*"},
        "logs:GetLogEvents": {log_arn + ":log-stream:*"},
    }
