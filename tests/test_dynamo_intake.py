"""Sale lab | Exercise DynamoDB request shapes and concurrent intake without AWS access."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta, timezone
from threading import Barrier, Lock

import pytest
from botocore.exceptions import ClientError
from botocore.session import Session
from botocore.validate import validate_parameters

from festiveops.adapters.dynamo_intake import DynamoIntake, incident_id


@dataclass(frozen=True)
class Event:
    """Minimal event from the trusted alarm parser."""

    timestamp: datetime = datetime(2026, 12, 20, 6, 30, 0, 123456, UTC)
    delivery_id: str = "delivery"
    state: str = "ALARM"
    service: str = "checkout"
    alarm_arn: str = "arn:aws:cloudwatch:ap-south-1:123456789012:alarm:checkout"


def _key(item):
    return item["pk"]["S"], item["sk"]["S"]


class _Table:
    """Validate boto requests, model atomic conditional writes and force paginated reads."""

    def __init__(self):
        self.rows = {}
        self.lock = Lock()
        self.model = Session().get_service_model("dynamodb")
        self.error = None
        self.writes = 0

    def _validate(self, operation, request):
        validate_parameters(request, self.model.operation_model(operation).input_shape)

    def get_item(self, **args):
        """Read one full item with strong consistency."""
        self._validate("GetItem", args)
        assert args["ConsistentRead"]
        with self.lock:
            return {"Item": self.rows.get(_key(args["Key"]), {})}

    def transact_write_items(self, **args):
        """Enforce every conditional put before committing any changes."""
        self._validate("TransactWriteItems", args)
        with self.lock:
            self.writes += 1
            if self.error:
                raise self.error
            pending = {}
            for request in args["TransactItems"]:
                put = request["Put"]
                item = put["Item"]
                key = _key(item)
                assert key not in pending
                prior = self.rows.get(key)
                if put["ConditionExpression"] == "attribute_not_exists(pk)":
                    ok = prior is None
                else:
                    assert put["ConditionExpression"] == "#ts = :old"
                    assert put["ExpressionAttributeNames"] == {"#ts": "timestamp"}
                    ok = prior and prior["timestamp"] == put["ExpressionAttributeValues"][":old"]
                if not ok:
                    raise ClientError({"Error": {"Code": "TransactionCanceledException"},
                                       "CancellationReasons": [{"Code": "ConditionalCheckFailed"}]},
                                      "TransactWriteItems")
                pending[key] = item
            self.rows.update(pending)

    def query(self, **args):
        """Return a maximum of one row per page and project only base keys for the GSI."""
        self._validate("Query", args)
        values = args["ExpressionAttributeValues"]
        if "IndexName" in args:
            assert args["IndexName"] == "Due"
            assert args["KeyConditionExpression"] == "due_pk = :p AND due_at <= :t"
            rows = [v for v in self.rows.values() if v.get("due_pk") == values[":p"]
                    and int(v["due_at"]["N"]) <= int(values[":t"]["N"])]
            rows.sort(key=lambda x: int(x["due_at"]["N"]))
            rows = [{k: row[k] for k in ("pk", "sk", "due_pk", "due_at")} for row in rows]
        else:
            assert args["ConsistentRead"]
            rows = [v for (pk, sk), v in sorted(self.rows.items())
                    if pk == values[":pk"]["S"] and sk.startswith(values[":prefix"]["S"])]
        if "ExclusiveStartKey" in args:
            rows = rows[rows.index(args["ExclusiveStartKey"]) + 1:]
        return {"Items": rows[:1], **({"LastEvaluatedKey": rows[0]} if len(rows) > 1 else {})}


def test_concurrent_delivery():
    """One hundred distinct deliveries of one occurrence produce one initial investigation."""
    table = _Table()
    gate = Barrier(100)

    def _deliver(i):
        gate.wait(timeout=20)
        return DynamoIntake(table, "Incidents").ingest(replace(Event(), delivery_id=str(i)))

    with ThreadPoolExecutor(max_workers=100) as pool:
        results = list(pool.map(_deliver, range(100)))
    assert results.count("opened") == 1 and results.count("duplicate") == 99
    assert len([k for k in table.rows if k[1] == "RECEIPT"]) == 100
    restarted = DynamoIntake(table, "Incidents")
    event = Event()
    work, = restarted.due(event.timestamp)
    assert work["work"] == "investigate" and work["timestamp"] == event.timestamp.isoformat()
    assert len(restarted.timeline(work["incident_id"])) == 1
    assert restarted.ingest(replace(event, delivery_id="0")) == "duplicate"
    assert restarted.ingest(replace(event, delivery_id="new", timestamp=event.timestamp + timedelta(seconds=1))) == "opened"
    assert len([k for k in table.rows if k[1] == "META"]) == 2
    assert not restarted.due(event.timestamp)


def test_order_recovery_and_gaps():
    """A stale alarm cannot reopen work. OK queues verification and missing data cannot close it."""
    table = _Table()
    store = DynamoIntake(table, "Incidents")
    event = Event()

    def _send(state, seconds):
        return store.ingest(replace(event, delivery_id=str(seconds), state=state,
                                    timestamp=event.timestamp + timedelta(seconds=seconds)))

    assert _send("OK", 1) == "observed"
    assert _send("ALARM", 0) == "stale"
    assert not store.due(event.timestamp + timedelta(seconds=10))
    assert _send("ALARM", 2) == "opened"
    assert _send("OK", 3) == "verify"
    assert _send("INSUFFICIENT_DATA", 4) == "observed"
    work, = store.due(event.timestamp + timedelta(seconds=5))
    assert work["work"] == "verify" and work["state"] == "INSUFFICIENT_DATA"
    assert work["started_at"] != work["timestamp"]
    assert [r["state"] for r in store.timeline(work["incident_id"])] == ["ALARM", "OK", "INSUFFICIENT_DATA"]
    shifted = (event.timestamp + timedelta(seconds=2)).astimezone(timezone(timedelta(hours=2)))
    assert work["incident_id"] == incident_id(event.alarm_arn, shifted)
    assert store.ingest(replace(event, delivery_id="late", timestamp=shifted)) == "duplicate"


def test_pagination_and_validation():
    """Keep separate alarm identities at the same instant and reject malformed events."""
    store = DynamoIntake(_Table(), "Incidents")
    event = Event()
    for i in range(3):
        store.ingest(replace(event, delivery_id=str(i), alarm_arn=event.alarm_arn + str(i)))
    assert len(store.due(event.timestamp, limit=2)) == 2
    with pytest.raises(ValueError):
        store.ingest(replace(event, timestamp=event.timestamp.replace(tzinfo=None)))
    with pytest.raises(ValueError):
        store.ingest(replace(event, state="CLOSED"))


@pytest.mark.parametrize("code", ["AccessDeniedException", "InternalServerError", "TransactionCanceledException"])
def test_no_ambiguous_retry(code):
    """Surface ambiguous or unclassified failures for queue redelivery without a second write."""
    table = _Table()
    table.error = ClientError({"Error": {"Code": code}}, "TransactWriteItems")
    with pytest.raises(ClientError):
        DynamoIntake(table, "Incidents").ingest(Event())
    assert table.writes == 1 and not table.rows


def test_head_conflict(monkeypatch):
    """Force OK to win after an older firing read the previous head but before it wrote."""
    table = _Table()
    store = DynamoIntake(table, "Incidents")
    event = Event()
    original = table.transact_write_items

    def _race(**request):
        monkeypatch.setattr(table, "transact_write_items", original)
        later = replace(event, timestamp=event.timestamp + timedelta(seconds=1),
                        state="OK", delivery_id="later")
        assert store.ingest(later) == "observed"
        original(**request)

    monkeypatch.setattr(table, "transact_write_items", _race)
    assert store.ingest(event) == "stale"
    assert not store.timeline(incident_id(event.alarm_arn, event.timestamp))
    assert not store.due(event.timestamp + timedelta(seconds=10))
