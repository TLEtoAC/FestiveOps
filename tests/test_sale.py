"""Evaluation | Check sale stack isolation and fail-closed operator preconditions offline."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest

from infra import operator
from infra.sale import settings, synthesize


def test_sale(tmp_path):
    """Verify isolated traffic paths, pinned architecture, IAM scope and alarm units."""
    cfg = settings()
    synthesize(cfg, tmp_path, "test", "offline")
    template = json.loads((tmp_path / f"{cfg.stack}.template.json").read_text())

    def _props(kind):
        return [r["Properties"] for r in template["Resources"].values() if r["Type"] == "AWS::" + kind]

    assert len(_props("ECS::Service")) == 3
    assert len(_props("EC2::Subnet")) == 2
    assert not _props("EC2::NatGateway")
    for rule in _props("EC2::SecurityGroupIngress"):
        assert "SourceSecurityGroupId" in rule
    assert _props("ElasticLoadBalancingV2::LoadBalancer")[0]["Scheme"] == "internal"
    assert _props("DynamoDB::Table")[0]["KeySchema"] == [{"AttributeName": "orderId", "KeyType": "HASH"}]
    tasks = _props("ECS::TaskDefinition")
    assert len(tasks) == 5 and all(t["RuntimePlatform"]["CpuArchitecture"] == "X86_64" for t in tasks)
    assert all(s["ServiceConnectConfiguration"]["Enabled"] for s in _props("ECS::Service"))
    alarms = {a["MetricName"]: a for a in _props("CloudWatch::Alarm")}
    assert set(alarms) == {"TargetResponseTime", "CPUUtilization", "Failed"}
    assert alarms["TargetResponseTime"]["ExtendedStatistic"] == "p95"
    assert alarms["TargetResponseTime"]["Threshold"] == cfg.p95_ms_max / 1000
    assert all(a["TreatMissingData"] == "missing" for a in alarms.values())
    statements = [s for p in _props("IAM::Policy") for s in p["PolicyDocument"]["Statement"]]
    orders, = [s for s in statements if "dynamodb:PutItem" in s["Action"]]
    assert orders["Resource"] != "*" and set(orders["Action"]) == {"dynamodb:GetItem", "dynamodb:PutItem"}
    publish, = [s for s in statements if "cloudwatch:PutMetricData" in s["Action"]]
    assert publish["Condition"]["StringEquals"]["cloudwatch:namespace"] == f"FestiveOps/{cfg.stack}"
    assert "ecs:UpdateService" not in json.dumps(statements)


@pytest.mark.parametrize("action", ["lab-up", "baseline", "inject", "demo-reset", "lab-down"])
def test_no_implicit_aws(monkeypatch, action):
    """Refuse all operations without opt-in before opening a session."""
    client = Mock()
    monkeypatch.setattr(operator.boto3, "Session", client)
    with pytest.raises(ValueError):
        operator.operate(action, None, {})
    client.assert_not_called()


def test_review_and_scope():
    """Require explicit budget review, bounded expiry and matching stack ownership."""
    now = datetime.now(UTC)
    env = dict(LAB_ACCOUNT="example", LAB_REGION="example", LAB_OWNER="lab",
               LAB_ACTION="lab-up", LAB_CONFIRM="demo", LAB_EXPIRES=(now + timedelta(hours=1)).isoformat())
    with pytest.raises(ValueError):
        operator.authorize(env, "demo", now)
    env["LAB_BUDGET_REVIEWED"] = "yes"
    operator.authorize(env, "demo", now)
    env["LAB_EXPIRES"] = (now + timedelta(hours=10)).isoformat()
    with pytest.raises(ValueError):
        operator.authorize(env, "demo", now)
    with pytest.raises(ValueError):
        operator.outputs({"Tags": []}, "lab")


def test_rollback():
    """An ECS waiter can succeed after a rollback. Reject the wrong definition."""
    ecs = Mock()
    ecs.describe_services.return_value = {"services": [
        dict(serviceName="primary", taskDefinition="normal", runningCount=1, desiredCount=1)]}
    operator.verify_services(ecs, "cluster", ["primary"], "normal", 1)
    with pytest.raises(ValueError):
        operator.verify_services(ecs, "cluster", ["primary"], "alternate", 1)


def test_preflight_redacts_denials():
    """Keep AWS exception messages and identity data out of read-only reports."""
    from botocore.exceptions import ClientError
    from infra.preflight import inspect_account

    session = Mock(region_name="example")
    session.client.return_value.get_caller_identity.return_value = {"Account": "sensitive"}
    session.client.return_value.get_credits.side_effect = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "sensitive"}}, "GetCredits")
    session.client.return_value.describe_budgets.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}
    session.client.return_value.describe_stacks.return_value = {"Stacks": [{"StackStatus": "CREATE_COMPLETE"}]}
    session.client.return_value.get_parameter.return_value = {"Parameter": {"Value": "example"}}
    session.client.return_value.get_service_quota.return_value = {"Quota": {"Value": 2}}
    report = inspect_account(session, "demo")
    assert "sensitive" not in str(report) and "AccessDeniedException" in report.values()
    assert report["CloudFormation"] == "CREATE_COMPLETE"
    assert report["Budgets visible (first page)"] == 0


@pytest.mark.parametrize("definition,count,changes", [
    ("normal", 1, {}), ("normal", 0, {"desiredCount": 1}),
    ("slow", 1, {"taskDefinition": "normal"}),
])
def test_targeted_reset(definition, count, changes):
    """Restore only changed capacity or revision and reject unknown revisions."""
    ecs = Mock()
    names = ["primary", "checkout", "standby"]
    ecs.describe_services.return_value = {"services": [
        dict(serviceName=name, taskDefinition=definition, desiredCount=count if i == 0 else 1)
        for i, name in enumerate(names)]}
    operator.reset_services(ecs, "lab", names, "normal", "slow")
    if changes:
        ecs.update_service.assert_called_once_with(cluster="lab", service="primary", **changes)
    else:
        ecs.update_service.assert_not_called()
    ecs.describe_services.return_value["services"][0]["taskDefinition"] = "unknown"
    with pytest.raises(ValueError, match="unexpected payment"):
        operator.reset_services(ecs, "lab", names, "normal", "slow")
