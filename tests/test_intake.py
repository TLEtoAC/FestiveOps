"""Phase 4 | Authenticate event metadata and replay after a lost acknowledgement."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from festiveops.intake import LocalIntake, consume_once, normalize, replay

ACCOUNT = "123456789012"
NAME = "FestiveOps-Sale-LatencyAlarm-test"
ARN = f"arn:aws:cloudwatch:ap-south-1:{ACCOUNT}:alarm:{NAME}"
EVENT = {"source": "aws.cloudwatch", "detail-type": "CloudWatch Alarm State Change",
         "account": ACCOUNT, "region": "ap-south-1", "resources": [ARN], "id": "delivery-1",
         "detail": {"alarmName": NAME, "state": {"value": "ALARM", "reason": "untrusted text",
                                               "timestamp": "2026-12-19T11:53:45.500+0530"}}}


@pytest.mark.parametrize("overrides", [
    {"source": "custom"}, {"detail-type": "other"}, {"account": "000000000000"},
    {"region": "eu-west-1"}, {"resources": [ARN + "-fake"]}, {"resources": [ARN, ARN]},
    {"detail": {"alarmName": NAME, "state": {"value": "OK", "timestamp": "2026-12-19"}}},
])
def test_untrusted(overrides):
    """A rejected message stays queued for redrive."""
    queue = Mock()
    queue.receive_message.return_value = {"Messages": [{"Body": json.dumps(EVENT | overrides)}]}
    store = Mock()
    with pytest.raises(ValueError):
        consume_once(queue, "queue", store, ACCOUNT, {ARN: "checkout"})
    queue.delete_message.assert_not_called()
    store.ingest.assert_not_called()


def test_commit_before_ack(tmp_path):
    """A crash after persistence must leave one investigation after redelivery."""
    event = normalize(EVENT, ACCOUNT, {ARN: "checkout"})
    assert event.timestamp.isoformat() == "2026-12-19T06:23:45.500000+00:00"
    assert "untrusted" not in repr(event)
    queue = Mock()
    queue.receive_message.return_value = {"Messages": [{"Body": json.dumps(EVENT), "ReceiptHandle": "r"}]}
    path = tmp_path / "intake.db"
    queue.delete_message.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        consume_once(queue, "queue", LocalIntake(path), ACCOUNT, {ARN: "checkout"})
    queue.delete_message.side_effect = None
    store = LocalIntake(path)
    assert consume_once(queue, "queue", store, ACCOUNT, {ARN: "checkout"}) == "duplicate"
    assert len(store.pending()) == 1
    assert ARN not in json.dumps(store.timeline())


def test_store_failure():
    """Do not delete an SQS delivery when the durable write failed."""
    queue, store = Mock(), Mock()
    queue.receive_message.return_value = {"Messages": [{"Body": json.dumps(EVENT), "ReceiptHandle": "r"}]}
    store.ingest.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        consume_once(queue, "queue", store, ACCOUNT, {ARN: "checkout"})
    queue.delete_message.assert_not_called()


def test_daily_evidence(tmp_path):
    """Real redacted history must be safe to replay multiple times."""
    store = LocalIntake(tmp_path / "intake.db")
    path = Path("docs/branches/faults-20261219.json")
    replay(path, store)
    first = store.timeline()
    replay(path, store)
    assert first == store.timeline()
    assert not store.pending()
    assert any(row["report"] and row["report"]["result"] == "Possible payment outage" for row in first)
    assert any(row["report"] and row["report"]["result"] == "Insufficient fresh evidence" for row in first)
