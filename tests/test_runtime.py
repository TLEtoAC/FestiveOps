"""Scheduled worker, durable transactions and route authorization against local AWS emulation."""

import json
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import boto3
import pytest
from moto import mock_aws

from festiveops import runtime
from festiveops.adapters import sale_loop
from festiveops.adapters.dynamo_intake import DynamoIntake, incident_id
from festiveops.adapters.llm import provider
from festiveops.trials import CASES, _Fixture, snapshot, trial
from tests.test_worker import _ACCOUNT, _ALARM_ARN, _alarm_message


@pytest.mark.parametrize("case", CASES)
def test_trials(case):
    """Check outcomes, action budgets, proposal-only mode and recovery windows."""
    row = trial(case)
    assert row["status"] == ("ESCALATED" if case == "unresolved" else "RESOLVED")
    assert row["changes"] == (0 if case == "natural" else 2 if case in ("retry", "unresolved", "compensation") else 1)
    if case != "unresolved":
        assert row["passes"] == 3
    for mode in ("observe", "dry_run"):
        assert trial(case, mode)["changes"] == 0


def test_fail_closed():
    """No fabricated approvals, missing samples, wrong generations or model fallback."""
    f = snapshot("slow-payment")
    initial = dict(status="OPEN", deadline=900)
    assert sale_loop.advance("i", initial, f, 60, None, "execute")["reason"] == "provider_failure"
    wait = sale_loop.advance("i", initial, f, 60, _Fixture(), "execute")
    assert wait["status"] == "APPROVAL"
    for change in (dict(approval_decision="reject"), dict(expires=120)):
        assert sale_loop.advance("i", wait | change, f, 120, None, "execute")["status"] == "ESCALATED"
    drift = sale_loop.advance("i", wait, f | dict(at=120, primary_version=222), 120, None, "execute")
    assert drift["reason"] == "drift"
    assert sale_loop.result(wait, "unknown", 120)["status"] == "ESCALATED"
    assert sale_loop.advance("i", initial | dict(passes=2), None, 120, None, "execute")["passes"] == 0
    pending = sale_loop.advance("i", initial, f | dict(ready=False), 60, None, "execute")
    ready = sale_loop.advance("i", pending, snapshot("natural"), 120, None, "execute")
    assert ready["passes"] == 0 and ready["after"] == 180


@pytest.mark.parametrize("lose_reply", [False, True])
@mock_aws
def test_scheduled_route(monkeypatch, lose_reply):
    """Drive SQS, conditional checkpoints, signed-in operator decision and isolated route effect."""
    region = "ap-south-1"
    db = boto3.client("dynamodb", region_name=region)
    queue = boto3.client("sqs", region_name=region)
    url = queue.create_queue(QueueName="alerts")["QueueUrl"]
    for name in ("incidents", "receipts", "routing"):
        attrs = dict(pk="S", sk="S")
        indexes = {}
        if name == "incidents":
            attrs.update(due_pk="S", due_at="N")
            indexes["GlobalSecondaryIndexes"] = [dict(IndexName="Due", Projection={"ProjectionType": "KEYS_ONLY"},
                KeySchema=[dict(AttributeName="due_pk", KeyType="HASH"), dict(AttributeName="due_at", KeyType="RANGE")])]
        db.create_table(TableName=name, BillingMode="PAY_PER_REQUEST", **indexes,
            AttributeDefinitions=[dict(AttributeName=k, AttributeType=v) for k, v in attrs.items()],
            KeySchema=[dict(AttributeName="pk", KeyType="HASH"), dict(AttributeName="sk", KeyType="RANGE")])
    now = int(time.time())
    start = datetime.fromtimestamp(now - 180, UTC)
    raw = json.loads(_alarm_message()["Body"])
    raw["detail"]["state"]["timestamp"] = start.isoformat()
    queue.send_message(QueueUrl=url, MessageBody=json.dumps(raw))
    inc = incident_id(_ALARM_ARN, start)
    store = DynamoIntake(db, "incidents")
    monkeypatch.setattr(runtime, "ENV", dict(EXPIRES=str(now + 900), ACCOUNT=_ACCOUNT, MODE="execute",
        INCIDENTS_TABLE="incidents", RECEIPTS_TABLE="receipts", ROUTING_TABLE="routing", QUEUE_URL=url,
        ALARMS=json.dumps([_ALARM_ARN]), MODEL_SECRET="dummy", ECS_CLUSTER="cluster",
        CHECKOUT_SERVICE="checkout", PAYMENT_SERVICE="payment"))
    fake = _Fixture()
    fake.settings = SimpleNamespace(provider="scripted", model="local")
    monkeypatch.setattr(provider, "StrandsDecisionProvider", lambda _: fake)
    secret = SimpleNamespace(get_secret_value=lambda **kw: {"SecretString": "{}"})
    monkeypatch.setattr(runtime, "_client", lambda name: {"dynamodb": db, "sqs": queue,
        "secretsmanager": secret, "ecs": object()}[name])
    f = snapshot("slow-payment") | dict(at=now - 120)
    monkeypatch.setattr(runtime, "_snapshot", lambda *_: f)
    dispatches = []

    def _dispatch(i, state, reconcile):
        dispatches.append(reconcile)
        response = runtime.actuate(dict(incident=i, action_id=state["action_id"], reconcile=reconcile), None)
        if lose_reply and not reconcile:
            raise TimeoutError("simulated lost response")
        return response["status"]

    monkeypatch.setattr(runtime, "_dispatch", _dispatch)
    runtime.scheduled({}, SimpleNamespace(get_remaining_time_in_millis=lambda: 55000))
    meta, state = runtime._load(store, inc)
    assert state["status"] == "APPROVAL"
    with pytest.raises(ValueError):
        runtime.actuate(dict(incident=inc, action_id=state["action_id"], reconcile=False), None)
    from festiveops.api import handler
    monkeypatch.setenv("INCIDENTS_TABLE", "incidents")
    monkeypatch.setenv("APPROVAL_TABLE", "receipts")
    monkeypatch.setenv("AWS_DEFAULT_REGION", region)
    approval = dict(rawPath=f"/v1/incidents/{inc}/approval",
        requestContext={"http": {"method": "POST"}, "authorizer": {"iam": {"userArn": "reviewer"}}},
        body=json.dumps(dict(digest=meta["approval_digest"], expected_version=meta["version"], decision="approve")))
    assert handler.lambda_handler(approval, None)["statusCode"] == 200
    assert handler.lambda_handler(approval, None)["statusCode"] == 409
    job, = store.due(datetime.fromtimestamp(now + 90, UTC))
    assert runtime._reserve(store, job, now + 60)
    assert not runtime._reserve(store, job, now + 60)
    f["at"] += 60
    if lose_reply:
        with pytest.raises(TimeoutError):
            runtime._tick(store, job, now + 60)
        assert runtime._load(store, inc)[1]["status"] == "INTENT"
        store = DynamoIntake(db, "incidents")
        runtime._tick(store, job, now + 120)
        assert dispatches == [False, True]
    else:
        runtime._tick(store, job, now + 60)
        assert dispatches == [False]
    assert runtime._load(store, inc)[1]["status"] == "VERIFY"
    assert DynamoIntake(db, "routing")._read("ROUTE#payment", "CURRENT")["upstream"] == "standby"
    assert len(store.timeline(inc)) >= 4
    f.update(route="standby", route_version=1, p95_ms=320)
    for n in range(3):
        f["at"] = (now // 60 + 2 + n) * 60
        runtime._tick(store, job, f["at"] + 60)
    assert store.get_incident(inc)["status"] == "RESOLVED"
    assert not store.due(datetime.fromtimestamp(now + 900, UTC))
    history = list(store._query(KeyConditionExpression="pk = :key",
                                ExpressionAttributeValues={":key": {"S": "HISTORY#checkout"}}))
    assert [r["outcome"] for r in history] == ["RESOLVED"]
    from infra.operator import reset_route
    with pytest.raises(ValueError):
        reset_route(db, "foreign")


@mock_aws
def test_actuator_global_lease():
    """Overlapping actions fail atomically, including changes to different services."""
    db = boto3.client("dynamodb", region_name="ap-south-1")
    db.create_table(TableName="receipts", BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[dict(AttributeName=k, AttributeType="S") for k in ("pk", "sk")],
        KeySchema=[dict(AttributeName="pk", KeyType="HASH"), dict(AttributeName="sk", KeyType="RANGE")])
    runtime._claim_write(db, "receipts", "a", "checkout", 100)
    with pytest.raises(db.exceptions.TransactionCanceledException):
        runtime._claim_write(db, "receipts", "b", "payment", 129)
    assert not DynamoIntake(db, "receipts")._read("ACTION#b", "CLAIM")
    runtime._claim_write(db, "receipts", "b", "payment", 130)
    with pytest.raises(db.exceptions.TransactionCanceledException):
        runtime._claim_write(db, "receipts", "a", "checkout", 200)


def test_provider_failure_is_sanitized():
    """Expose a provider HTTP failure without copying credentials into the checkpoint."""
    def _reject(*args):
        error = RuntimeError("sensitive provider response")
        error.status_code = 401
        raise error

    state = sale_loop.advance("i", dict(status="OPEN", deadline=900), snapshot("slow-payment"),
                              60, SimpleNamespace(decide=_reject), "execute")
    assert state["status"] == "ESCALATED" and state["reason"] == "provider_failure"
    assert state["provider_http_status"] == 401 and "sensitive" not in json.dumps(state)
