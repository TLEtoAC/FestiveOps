"""Phase 4 | Verify operator API routes, IAM checks, pagination and 409 conflicts."""

import json
from datetime import UTC, datetime, timedelta

from botocore.exceptions import ClientError

from festiveops.adapters.dynamo_intake import DynamoIntake, incident_id
from festiveops.api.handler import handle_request
from tests.test_dynamo_intake import Event, _Table, _key


class _ApiTable(_Table):
    """Extend the offline DynamoDB stub with conditional update_item support."""

    def update_item(self, **args):
        """Apply conditional META updates for approval and stop controls."""
        self._validate("UpdateItem", args)
        key = _key(args["Key"])
        with self.lock:
            row = self.rows.get(key)
            if row is None:
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
            vals = args["ExpressionAttributeValues"]
            expected = vals[":expected"]
            if row.get("version") != expected:
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
            cond = args["ConditionExpression"]
            if "approval_digest" in cond:
                if (row.get("approval_digest") != vals[":digest"]
                        or "approval_decision" in row
                        or "stopped_at" in row):
                    raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
                updated = dict(row, version=vals[":next_ver"], approval_decision=vals[":decision"],
                               approval_actor=vals[":actor"], approval_at=vals[":at"])
            else:
                updated = dict(row, version=vals[":next_ver"], stopped_at=vals[":at"],
                               stopped_by=vals[":actor"], status=vals[":st"])
            self.rows[key] = updated
            return {"Attributes": dict(updated)}


def _req(method: str, path: str, body: dict | None = None, query: dict | None = None, iam: bool = True) -> dict:
    ctx = {"http": {"method": method}}
    if iam:
        ctx["authorizer"] = {"iam": {"userArn": "arn:aws:iam::123456789012:user/operator"}}
    req = {"rawPath": path, "requestContext": ctx}
    if body is not None:
        req["body"] = json.dumps(body)
    if query is not None:
        req["queryStringParameters"] = query
    return req


def test_operator_api_reads_approvals_conflicts_and_stop():
    """Verify 403, 404, pagination, single-use 409 approvals and stop blocking."""
    table = _ApiTable()
    store = DynamoIntake(table, "FestiveOps-Intake-Incidents")
    ev1 = Event(delivery_id="d1", state="ALARM")
    ev2 = Event(delivery_id="d2", state="OK", timestamp=ev1.timestamp + timedelta(minutes=1))
    assert store.ingest(ev1) == "opened"
    assert store.ingest(ev2) == "verify"
    inc = incident_id(ev1.alarm_arn, ev1.timestamp)

    # Seed an outstanding approval digest on the incident META record.
    table.rows[("INCIDENT#" + inc, "META")]["approval_digest"] = {"S": "sha256:abc"}

    assert handle_request(_req("GET", f"/v1/incidents/{inc}", iam=False), store)["statusCode"] == 403
    assert handle_request(_req("GET", "/v1/incidents/missing"), store)["statusCode"] == 404

    got = handle_request(_req("GET", f"/v1/incidents/{inc}"), store)
    assert got["statusCode"] == 200
    assert json.loads(got["body"])["version"] == 1

    # Paginate events 1 per page.
    p1 = handle_request(_req("GET", f"/v1/incidents/{inc}/events", query={"limit": "1"}), store)
    b1 = json.loads(p1["body"])
    assert p1["statusCode"] == 200 and len(b1["events"]) == 1 and b1["next_cursor"]
    p2 = handle_request(_req("GET", f"/v1/incidents/{inc}/events", query={"limit": "1", "cursor": b1["next_cursor"]}), store)
    b2 = json.loads(p2["body"])
    assert len(b2["events"]) == 1 and b2["next_cursor"] is None

    # Wrong digest or stale version returns 409.
    bad_digest = handle_request(_req("POST", f"/v1/incidents/{inc}/approval",
                                     {"digest": "wrong", "expected_version": 1, "decision": "approve"}), store)
    assert bad_digest["statusCode"] == 409

    now = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)
    ok = handle_request(_req("POST", f"/v1/incidents/{inc}/approval",
                             {"digest": "sha256:abc", "expected_version": 1, "decision": "approve"}), store, now=now)
    assert ok["statusCode"] == 200
    assert json.loads(ok["body"])["version"] == 2

    # Replay / double approval returns 409.
    replay = handle_request(_req("POST", f"/v1/incidents/{inc}/approval",
                                 {"digest": "sha256:abc", "expected_version": 2, "decision": "approve"}), store, now=now)
    assert replay["statusCode"] == 409

    # Stop succeeds and increments version.
    stopped = handle_request(_req("POST", f"/v1/incidents/{inc}/stop"), store, now=now)
    assert stopped["statusCode"] == 200
    body = json.loads(stopped["body"])
    assert body["status"] == "STOPPED" and body["version"] == 3
