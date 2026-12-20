"""Phase 4 | Inspect synthesized alarm routing, dead letters and the unattached consumer."""

import json

import pytest

from infra.intake import synthesize

ACCOUNT = "123456789012"
ALARMS = [f"arn:aws:cloudwatch:ap-south-1:{ACCOUNT}:alarm:FestiveOps-Sale-{name}Alarm1234-test"
          for name in ("CPU", "Latency", "Errors")]


@pytest.fixture(scope="module")
def assembly(tmp_path_factory):
    """Synthesize without AWS access once for all infrastructure assertions."""
    path = tmp_path_factory.mktemp("intake")
    synthesize(path, ACCOUNT, ALARMS)
    return json.loads((path / "FestiveOps-Intake.template.json").read_text())


@pytest.mark.parametrize("account,alarms", [
    ("abc", ALARMS), ("111111111111", ALARMS), (ACCOUNT, ALARMS[:2]),
    (ACCOUNT, ALARMS + [ALARMS[0]]), (ACCOUNT, [ALARMS[0]] * 3),
    (ACCOUNT, [ALARMS[0].replace("ap-south-1", "us-east-1"), *ALARMS[1:]]),
    (ACCOUNT, [ALARMS[0].replace("Sale-", "Other-"), *ALARMS[1:]]),
    (ACCOUNT, [ALARMS[0] + "*", *ALARMS[1:]]),
    (ACCOUNT, [ALARMS[0] + "A" * 256, *ALARMS[1:]]),
    (ACCOUNT, [{"prefix": "arn:"}, *ALARMS[1:]]),
])
def test_reject_untrusted_sources(tmp_path, account, alarms):
    """Do not write an assembly if a rule could match unexpected events."""
    with pytest.raises(ValueError):
        synthesize(tmp_path, account, alarms)
    assert not list(tmp_path.iterdir())


def _arn(name):
    return {"Fn::GetAtt": [name, "Arn"]}


def test_event_path(assembly):
    """Enforce exact rule-only send privileges on the inbox and the delivery DLQ."""
    resources = assembly["Resources"]
    rule = resources["AlarmChanges"]["Properties"]
    assert rule["EventPattern"] == {
        "source": ["aws.cloudwatch"], "detail-type": ["CloudWatch Alarm State Change"],
        "account": [ACCOUNT], "region": ["ap-south-1"], "resources": ALARMS,
        "detail": {"state": {"value": ["ALARM", "OK", "INSUFFICIENT_DATA"]}}}
    target, = rule["Targets"]
    assert target["Arn"] == _arn("Alerts")
    assert target["DeadLetterConfig"] == {"Arn": _arn("DeliveryDLQ")}
    arn = f"arn:aws:events:ap-south-1:{ACCOUNT}:rule/{rule['Name']}"
    for name in ("Alerts", "DeliveryDLQ"):
        policy = resources[name + "Policy"]["Properties"]
        assert name + "Policy" in resources["AlarmChanges"]["DependsOn"]
        assert policy["Queues"] == [{"Ref": name}]
        allow, deny = policy["PolicyDocument"]["Statement"]
        assert allow["Principal"] == {"Service": "events.amazonaws.com"}
        assert allow["Effect"] == "Allow" and allow["Condition"] == {"ArnEquals": {"aws:SourceArn": arn}}
        assert deny["Effect"] == "Deny" and deny["Principal"] == "*"
        assert deny["Condition"] == {"ArnNotEquals": {"aws:SourceArn": arn}}
        for stmt in (allow, deny):
            assert stmt["Action"] == "sqs:SendMessage" and stmt["Resource"] == _arn(name)


def test_dead_letters(assembly):
    """Separate processing failures from failed delivery and watch both queues."""
    resources = assembly["Resources"]
    inbox = resources["Alerts"]["Properties"]
    assert not inbox.get("FifoQueue")
    assert inbox["RedrivePolicy"] == {"deadLetterTargetArn": _arn("ProcessingDLQ"), "maxReceiveCount": 5}
    assert inbox["ReceiveMessageWaitTimeSeconds"] < inbox["VisibilityTimeout"]
    for name in ("DeliveryDLQ", "ProcessingDLQ"):
        queue = resources[name]["Properties"]
        assert queue["MessageRetentionPeriod"] == 14 * 86400
        assert queue["SqsManagedSseEnabled"]
        alarm = resources[name + "Alarm"]["Properties"]
        assert alarm["Dimensions"] == [{"Name": "QueueName", "Value": {"Fn::GetAtt": [name, "QueueName"]}}]
        assert alarm["MetricName"] == "ApproximateNumberOfMessagesVisible"
        assert alarm["Threshold"] == 0 and alarm["ComparisonOperator"] == "GreaterThanThreshold"


def test_store_and_consumer(assembly):
    """Allow only queue consumption, scoped database reads and transactional puts."""
    resources = assembly["Resources"]
    table = resources["Incidents"]["Properties"]
    assert table["BillingMode"] == "PAY_PER_REQUEST"
    assert {a["AttributeName"]: a["AttributeType"] for a in table["AttributeDefinitions"]} == {
        "pk": "S", "sk": "S", "due_pk": "S", "due_at": "N"}
    due, = table["GlobalSecondaryIndexes"]
    assert due["IndexName"] == "Due"
    for obj, keys in ((table, ["pk", "sk"]), (due, ["due_pk", "due_at"])):
        assert obj["KeySchema"] == [dict(AttributeName=k, KeyType=t) for k, t in zip(keys, ["HASH", "RANGE"])]
    consumer = resources["Consumer"]["Properties"]
    assert not {"Users", "Groups", "Roles"}.intersection(consumer)
    receive, read, query, write = consumer["PolicyDocument"]["Statement"]
    assert receive == dict(Effect="Allow", Action=["sqs:ReceiveMessage", "sqs:DeleteMessage"], Resource=_arn("Alerts"))
    assert read == dict(Effect="Allow", Action=["dynamodb:GetItem", "dynamodb:Query"], Resource=_arn("Incidents"))
    assert query == dict(Effect="Allow", Action=["dynamodb:Query"],
                         Resource={"Fn::Join": ["", [_arn("Incidents"), "/index/Due"]]})
    assert write == dict(Effect="Allow", Action=["dynamodb:PutItem"], Resource=_arn("Incidents"),
                         Condition={"StringEquals": {"dynamodb:EnclosingOperation": "TransactWriteItems"}})
    for key, resource in (("QueueUrl", "Alerts"), ("TableName", "Incidents"), ("ConsumerPolicyArn", "Consumer")):
        assert assembly["Outputs"][key]["Value"] == {"Ref": resource}
