"""Sale lab | Atomically index validated alarm transitions and retain their audit trail.

The latest item per alarm is the sole scheduling pointer. Each firing has an
immutable incident record and ordered timeline. Due queries are hints only and
never authorize a write or substitute for a worker's conditional lease.
"""

import base64
import hashlib
import json
import math
import random
import time
from datetime import UTC, datetime

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError


def _stamp(value):
    if value.utcoffset() is None:
        raise ValueError("Expected timezone-aware alarm time")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def incident_id(alarm_arn: str, timestamp: datetime) -> str:
    """Return a stable occurrence identifier independent of delivery IDs and offsets."""
    return hashlib.sha256(f"{alarm_arn}\n{_stamp(timestamp)}".encode()).hexdigest()


def _encode(**fields):
    return {key: TypeSerializer().serialize(value) for key, value in fields.items()}


def _decode(item):
    return {key: TypeDeserializer().deserialize(value) for key, value in item.items()}


def _conflict(error):
    code = error.response["Error"]["Code"]
    if code == "TransactionConflictException":
        return True
    reasons = error.response.get("CancellationReasons", [])
    codes = {r.get("Code") for r in reasons} - {None, "None"}
    return (code == "TransactionCanceledException" and bool(codes)
            and codes <= {"ConditionalCheckFailed", "TransactionConflict"})


class DynamoIntake:
    """Persist trusted, normalized events with a boto3 DynamoDB client and composite-key table."""

    def __init__(self, client, table):
        self.client = client
        self.table = table

    def _read(self, pk, sk):
        response = self.client.get_item(TableName=self.table, Key=_encode(pk=pk, sk=sk),
                                        ConsistentRead=True)
        return _decode(response.get("Item", {}))

    def _put(self, fields):
        return dict(TableName=self.table, Item=_encode(**fields),
                    ConditionExpression="attribute_not_exists(pk)")

    def ingest(self, event) -> str:
        """Return opened, verify, observed, stale or duplicate after a durable decision.

        On a definite write conflict reload the winning head and reclassify.
        Propagate uncertain outcomes and throttling so the queue retains the event.
        """
        if event.state not in ("ALARM", "OK", "INSUFFICIENT_DATA"):
            raise ValueError("Unknown alarm state")
        if not all(isinstance(field, str) and field.strip()
                   for field in (event.delivery_id, event.alarm_arn, event.service)):
            raise ValueError("Missing alarm identity")
        stamp = _stamp(event.timestamp)
        pk = "ALARM#" + event.alarm_arn
        delivery = dict(pk="DELIVERY#" + event.delivery_id, sk="RECEIPT",
                        alarm_arn=event.alarm_arn, timestamp=stamp, state=event.state)
        for attempt in range(8):
            if self._read(delivery["pk"], delivery["sk"]):
                return "duplicate"
            old = self._read(pk, "LATEST")
            try:
                if old and stamp <= old["timestamp"]:
                    # The head only advances, so this decision cannot become stale itself.
                    seen = stamp == old["timestamp"] or self._read(pk, "AT#" + stamp)
                    outcome = "duplicate" if seen else "stale"
                    receipt = self._put(dict(delivery, outcome=outcome))
                    self.client.transact_write_items(TransactItems=[{"Put": receipt}])
                    return outcome
                return self._advance(event, old, pk, stamp, delivery)
            except ClientError as exc:
                if not _conflict(exc) or attempt == 7:
                    raise
                time.sleep(random.uniform(0, min(0.25, 0.01 * 2**attempt)))

    def _advance(self, event, old, pk, stamp, delivery):
        head = dict(old, pk=pk, sk="LATEST", alarm_arn=event.alarm_arn, service=event.service,
                    state=event.state, timestamp=stamp)
        outcome = "observed"
        writes = []
        if event.state == "ALARM":
            occurrence = incident_id(event.alarm_arn, event.timestamp)
            head.update(incident_id=occurrence, started_at=stamp, work="investigate")
            writes.append(self._put(dict(pk="INCIDENT#" + occurrence, sk="META",
                                         alarm_arn=event.alarm_arn, service=event.service,
                                         started_at=stamp, version=1, status="OPEN")))
            outcome = "opened"
        elif event.state == "OK" and "incident_id" in head:
            head["work"] = "verify"
            outcome = "verify"
        if outcome in ("opened", "verify"):
            head.update(due_pk="DUE", due_at=math.floor(event.timestamp.timestamp()))
        if "incident_id" in head:
            writes.append(self._put(dict(pk="INCIDENT#" + head["incident_id"], sk="AT#" + stamp,
                                         timestamp=stamp, state=event.state, outcome=outcome,
                                         service=event.service, work=head["work"])))
        latest = self._put(head)
        if old:
            latest.update(ConditionExpression="#ts = :old", ExpressionAttributeNames={"#ts": "timestamp"},
                          ExpressionAttributeValues={":old": {"S": old["timestamp"]}})
        writes.extend([latest, self._put(dict(delivery, outcome=outcome)),
                       self._put(dict(pk=pk, sk="AT#" + stamp, state=event.state))])
        self.client.transact_write_items(TransactItems=[{"Put": write} for write in writes])
        return outcome

    def _query(self, **params):
        while True:
            page = self.client.query(TableName=self.table, **params)
            for item in page["Items"]:
                yield _decode(item)
            if not page.get("LastEvaluatedKey"):
                return
            params["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def timeline(self, incident_id: str) -> list[dict]:
        """Read one occurrence's transitions in chronological order from the base table."""
        rows = self._query(KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)",
                           ExpressionAttributeValues={":pk": {"S": "INCIDENT#" + incident_id},
                                                      ":prefix": {"S": "AT#"}}, ConsistentRead=True)
        return [{k: v for k, v in row.items() if k not in ("pk", "sk")} for row in rows]

    def due(self, now: datetime, limit: int = 25) -> list[dict]:
        """Recheck eventual Due-index candidates with strong reads before returning work hints."""
        if now.utcoffset() is None or limit < 1:
            raise ValueError("Expected an aware time and positive limit")
        cutoff = math.floor(now.timestamp())
        rows = self._query(IndexName="Due", Limit=limit, KeyConditionExpression="due_pk = :p AND due_at <= :t",
                           ExpressionAttributeValues={":p": {"S": "DUE"}, ":t": {"N": str(cutoff)}})
        result = []
        for row in rows:
            item = self._read(row["pk"], row["sk"])
            if (item.get("due_pk") == "DUE" and item["due_at"] <= cutoff
                    and item["due_at"] == row["due_at"]):
                result.append({k: item[k] for k in ("incident_id", "service", "alarm_arn", "work",
                                                    "state", "started_at", "timestamp")}
                              | {"due_at": int(item["due_at"])})
                if len(result) == limit:
                    break
        return result

    def get_incident(self, incident_id: str) -> dict | None:
        """Read one incident's metadata record with strong consistency."""
        if not isinstance(incident_id, str) or not incident_id.strip():
            raise ValueError("incident_id is required")
        item = self._read("INCIDENT#" + incident_id.strip(), "META")
        if not item:
            return None
        result = {k: v for k, v in item.items() if k not in ("pk", "sk")}
        if "version" in result:
            result["version"] = int(result["version"])
        return result

    def events_page(self, incident_id: str, cursor: str | None = None, limit: int = 50) -> tuple[list[dict], str | None]:
        """Return ordered timeline events for one incident with optional cursor pagination."""
        if not isinstance(incident_id, str) or not incident_id.strip() or limit < 1:
            raise ValueError("Expected a valid incident_id and positive limit")
        params = dict(
            TableName=self.table,
            Limit=limit,
            KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)",
            ExpressionAttributeValues={":pk": {"S": "INCIDENT#" + incident_id.strip()},
                                       ":prefix": {"S": "AT#"}},
            ConsistentRead=True,
        )
        if cursor:
            try:
                raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
                params["ExclusiveStartKey"] = json.loads(raw)
            except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("Invalid pagination cursor") from exc
        page = self.client.query(**params)
        items = [{k: v for k, v in _decode(row).items() if k not in ("pk", "sk")} for row in page["Items"]]
        last = page.get("LastEvaluatedKey")
        next_cursor = base64.urlsafe_b64encode(json.dumps(last).encode("utf-8")).decode("ascii") if last else None
        return items, next_cursor

    def record_approval(
        self,
        incident_id: str,
        digest: str,
        expected_version: int,
        decision: str,
        actor: str,
        decided_at: datetime,
    ) -> dict:
        """Conditionally record a single-use operator approval or rejection."""
        if decision not in ("approve", "reject"):
            raise ValueError("decision must be approve or reject")
        if not isinstance(digest, str) or not digest.strip() or not actor.strip() or expected_version < 1:
            raise ValueError("Invalid approval parameters")
        stamp = _stamp(decided_at)
        existing = self.get_incident(incident_id)
        if existing is None:
            raise KeyError(incident_id)
        if "checkpoint" in existing and (existing.get("status") != "APPROVAL"
                or json.loads(existing["checkpoint"])["expires"] <= decided_at.timestamp()):
            raise ValueError("Approval expired or no longer pending")
        try:
            response = self.client.update_item(
                TableName=self.table,
                Key=_encode(pk="INCIDENT#" + incident_id.strip(), sk="META"),
                ConditionExpression=(
                    "attribute_exists(pk) AND #ver = :expected AND approval_digest = :digest "
                    "AND attribute_not_exists(approval_decision) AND attribute_not_exists(stopped_at)"
                ),
                UpdateExpression=(
                    "SET #ver = :next_ver, approval_decision = :decision, "
                    "approval_actor = :actor, approval_at = :at"
                ),
                ExpressionAttributeNames={"#ver": "version"},
                ExpressionAttributeValues={
                    f":{k}": v for k, v in _encode(
                        expected=expected_version,
                        next_ver=expected_version + 1,
                        digest=digest.strip(),
                        decision=decision,
                        actor=actor.strip(),
                        at=stamp,
                    ).items()
                },
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ValueError("Stale, mismatched, consumed or stopped approval") from exc
            raise
        result = {k: v for k, v in _decode(response["Attributes"]).items() if k not in ("pk", "sk")}
        result["version"] = int(result["version"])
        return result

    def request_stop(self, incident_id: str, actor: str, stopped_at: datetime) -> dict:
        """Persist an operator stop request to block further actuator dispatch."""
        if not actor.strip():
            raise ValueError("actor is required")
        stamp = _stamp(stopped_at)
        existing = self.get_incident(incident_id)
        if existing is None:
            raise KeyError(incident_id)
        current_ver = int(existing.get("version", 1))
        try:
            response = self.client.update_item(
                TableName=self.table,
                Key=_encode(pk="INCIDENT#" + incident_id.strip(), sk="META"),
                ConditionExpression="attribute_exists(pk) AND #ver = :expected",
                UpdateExpression="SET #ver = :next_ver, stopped_at = :at, stopped_by = :actor, #st = :st",
                ExpressionAttributeNames={"#ver": "version", "#st": "status"},
                ExpressionAttributeValues={
                    f":{k}": v for k, v in _encode(
                        expected=current_ver,
                        next_ver=current_ver + 1,
                        at=stamp,
                        actor=actor.strip(),
                        st="STOPPED",
                    ).items()
                },
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ValueError("Concurrent update while stopping incident") from exc
            raise
        result = {k: v for k, v in _decode(response["Attributes"]).items() if k not in ("pk", "sk")}
        result["version"] = int(result["version"])
        return result
