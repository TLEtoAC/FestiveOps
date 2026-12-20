"""Phase 6 | Isolated AWS Lambda entrypoint for allowlisted actuator execution."""

import json
import os

import boto3

from festiveops.adapters.aws_actuator import AwsSaleActuator
from festiveops.core.contracts import Proposal


def handle_invocation(payload: dict, actuator: AwsSaleActuator) -> dict:
    """Validate and execute one fenced actuator request or return a structured error."""
    try:
        action_id = str(payload["action_id"])
        fencing_token = int(payload["fencing_token"])
        proposal = Proposal.model_validate_json(json.dumps(payload["proposal"]))
        mode = payload.get("mode", "execute")
    except (KeyError, TypeError, ValueError) as exc:
        return {"statusCode": 400, "body": {"error": f"Invalid actuator payload: {exc}"}}

    try:
        if mode == "reconcile":
            receipt = actuator.reconcile(action_id, proposal)
        else:
            receipt = actuator.execute_action(action_id, proposal, fencing_token=fencing_token)
    except ValueError as exc:
        return {"statusCode": 409, "body": {"error": str(exc)}}

    return {
        "statusCode": 200,
        "body": {
            "action_id": receipt.action_id,
            "status": receipt.status,
            "target": receipt.target,
            "action": receipt.action,
            "desired": receipt.desired,
            "recorded_at": receipt.recorded_at,
        },
    }


def lambda_handler(event: dict, _context: object) -> dict:
    """AWS Lambda entrypoint configured via cluster, service and table env vars."""
    actuator = AwsSaleActuator(
        boto3.client("ecs"),
        boto3.client("dynamodb"),
        cluster=os.environ["ECS_CLUSTER"],
        services={"checkout": os.environ["CHECKOUT_SERVICE"], "payment": os.environ["PAYMENT_SERVICE"]},
        receipts_table=os.environ["RECEIPTS_TABLE"],
        routing_table=os.environ.get("ROUTING_TABLE", ""),
    )
    return handle_invocation(event, actuator)
