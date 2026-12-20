"""Phase 4 | API Gateway HTTP API v2 handler for operator reads, approvals and stops."""

import json
import os
import re
from datetime import UTC, datetime

import boto3

from festiveops.adapters.dynamo_intake import DynamoIntake, _encode

_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _json(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body, default=int),
    }


def _actor(event: dict) -> str:
    iam = event.get("requestContext", {}).get("authorizer", {}).get("iam", {})
    caller = iam.get("userArn") or iam.get("callerId") or ""
    if not isinstance(caller, str) or not caller.strip():
        raise PermissionError("IAM caller identity is required")
    return caller.strip()


def handle_request(event: dict, store: DynamoIntake, now: datetime | None = None) -> dict:
    """Route one API Gateway HTTP API v2 request against DynamoIntake."""
    try:
        actor = _actor(event)
    except PermissionError as exc:
        return _json(403, {"error": str(exc)})

    method = event.get("requestContext", {}).get("http", {}).get("method", "").upper()
    path = event.get("rawPath", "")
    parts = [p for p in path.split("/") if p]
    if len(parts) < 3 or parts[0] != "v1" or parts[1] != "incidents" or not _ID_PATTERN.fullmatch(parts[2]):
        return _json(404, {"error": "Not found"})
    incident_id = parts[2]
    current_time = now or datetime.now(UTC)

    if method == "GET" and len(parts) == 3:
        incident = store.get_incident(incident_id)
        if not incident:
            return _json(404, {"error": "Incident not found"})
        if "checkpoint" in incident:
            state = json.loads(incident.pop("checkpoint"))
            incident["progress"] = state
            incident["remaining"] = {k: max(0, limit - state.get(k, 0))
                                      for k, limit in (("changes", 2), ("reads", 20), ("turns", 12))}
            incident["remaining"]["seconds"] = max(0, state["deadline"] - int(current_time.timestamp()))
        return _json(200, incident)

    if method == "GET" and len(parts) == 4 and parts[3] == "events":
        if store.get_incident(incident_id) is None:
            return _json(404, {"error": "Incident not found"})
        query = event.get("queryStringParameters") or {}
        cursor = query.get("cursor")
        try:
            limit = int(query.get("limit", 50))
            items, next_cursor = store.events_page(incident_id, cursor=cursor, limit=limit)
        except ValueError as exc:
            return _json(400, {"error": str(exc)})
        return _json(200, {"events": items, "next_cursor": next_cursor})

    if method == "POST" and len(parts) == 4 and parts[3] == "approval":
        try:
            payload = json.loads(event.get("body") or "{}")
            digest = payload["digest"]
            if not isinstance(digest, str):
                raise ValueError("Invalid digest")
            expected_version = int(payload["expected_version"])
            decision = payload["decision"]
        except (TypeError, ValueError, KeyError, json.JSONDecodeError):
            return _json(400, {"error": "Expected JSON with digest, expected_version and decision"})
        try:
            updated = store.record_approval(
                incident_id=incident_id,
                digest=digest,
                expected_version=expected_version,
                decision=decision,
                actor=actor,
                decided_at=current_time,
            )
            return _json(200, updated)
        except KeyError:
            return _json(404, {"error": "Incident not found"})
        except ValueError as exc:
            return _json(409, {"error": str(exc)})

    if method == "POST" and len(parts) == 4 and parts[3] == "stop":
        try:
            updated = store.request_stop(incident_id=incident_id, actor=actor, stopped_at=current_time)
            return _json(200, updated)
        except KeyError:
            return _json(404, {"error": "Incident not found"})
        except ValueError as exc:
            return _json(409, {"error": str(exc)})

    return _json(404, {"error": "Not found"})


def lambda_handler(event: dict, _context: object) -> dict:
    """AWS Lambda entrypoint configured with INCIDENTS_TABLE."""
    table = os.environ["INCIDENTS_TABLE"]
    client = boto3.client("dynamodb")
    response = handle_request(event, DynamoIntake(client, table))
    # Only the IAM-authenticated API role can issue a proof outside the worker table.
    if (response["statusCode"] == 200 and event.get("rawPath", "").endswith("/approval")
            and os.getenv("APPROVAL_TABLE")):
        meta = json.loads(response["body"])
        if meta["approval_decision"] == "approve":
            s = json.loads(meta["checkpoint"])
            client.put_item(TableName=os.environ["APPROVAL_TABLE"], ConditionExpression="attribute_not_exists(pk)",
                Item=_encode(pk="APPROVAL#" + meta["approval_digest"], sk="PROOF",
                    actor=meta["approval_actor"], incident=event["rawPath"].split("/")[3],
                    expires=s["expires"], restore_version=s["proposal"]["generation"] + 1))
    return response
