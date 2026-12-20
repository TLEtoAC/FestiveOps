"""Phase 6 | Isolated AWS actuator with generation checks, receipts and reconciliation."""

import time
from dataclasses import dataclass
from datetime import UTC, datetime

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

from festiveops.core.contracts import Proposal
from .aws_observer import generation as service_generation


def _encode(**fields) -> dict:
    return {k: TypeSerializer().serialize(v) for k, v in fields.items()}


def _decode(item: dict) -> dict:
    return {k: TypeDeserializer().deserialize(v) for k, v in item.items()}


@dataclass(frozen=True)
class ActionReceipt:
    """Recorded outcome of one idempotent actuator dispatch."""

    action_id: str
    status: str
    target: str
    action: str
    desired: int
    recorded_at: str


class AwsSaleActuator:
    """Execute allowlisted, generation-checked ECS and routing updates with receipts."""

    def __init__(
        self,
        ecs,
        dynamodb,
        *,
        cluster: str,
        services: dict[str, str],
        receipts_table: str,
        routing_table: str = "",
        max_replicas: int = 3,
        authorize_route=None,
    ):
        """Bind scoped AWS clients and allowlisted resource mappings."""
        self.ecs = ecs
        self.dynamodb = dynamodb
        self.cluster = cluster
        self.services = dict(services)
        self.receipts_table = receipts_table
        self.routing_table = routing_table
        self.max_replicas = max_replicas
        self.authorize_route = authorize_route

    def _get_receipt(self, action_id: str) -> ActionReceipt | None:
        resp = self.dynamodb.get_item(
            TableName=self.receipts_table,
            Key=_encode(pk="ACTION#" + action_id, sk="RECEIPT"),
            ConsistentRead=True,
        )
        item = resp.get("Item")
        if not item:
            return None
        row = _decode(item)
        return ActionReceipt(
            action_id=row["action_id"],
            status=row["status"],
            target=row["target"],
            action=row["action"],
            desired=int(row["desired"]),
            recorded_at=row["recorded_at"],
        )

    def _put_receipt(self, receipt: ActionReceipt) -> None:
        self.dynamodb.put_item(
            TableName=self.receipts_table,
            Item=_encode(
                pk="ACTION#" + receipt.action_id,
                sk="RECEIPT",
                action_id=receipt.action_id,
                status=receipt.status,
                target=receipt.target,
                action=receipt.action,
                desired=receipt.desired,
                recorded_at=receipt.recorded_at,
            ),
            ConditionExpression="attribute_not_exists(pk)",
        )

    def _describe_ecs(self, target: str) -> tuple[str, int, int, int]:
        service_name = self.services.get(target)
        if not service_name:
            raise ValueError(f"Unregistered target: {target}")
        resp = self.ecs.describe_services(cluster=self.cluster, services=[service_name])
        svcs = resp.get("services") or []
        if len(svcs) != 1:
            raise ValueError(f"Missing ECS service for {target}")
        svc = svcs[0]
        generation = service_generation(svc)
        return service_name, int(svc["desiredCount"]), int(svc["runningCount"]), generation

    def _validate_proposal(self, proposal: Proposal) -> str:
        if proposal.target == "checkout" and proposal.action == "set_replicas":
            service_name, desired, _running, generation = self._describe_ecs("checkout")
            if proposal.generation != generation:
                raise ValueError("Stale checkout generation")
            if not 1 <= proposal.desired <= self.max_replicas or proposal.desired != desired + 1 or _running != desired:
                raise ValueError("Out-of-bounds checkout replica target")
            return service_name
        if proposal.target == "payment" and proposal.action == "restore_payment_capacity":
            service_name, desired, running, generation = self._describe_ecs("payment")
            if proposal.generation != generation or desired != 0 or running != 0 or proposal.desired != 1:
                raise ValueError("Payment restore preconditions failed")
            return service_name
        if proposal.target == "payment" and proposal.action == "switch_upstream":
            if not self.authorize_route or not self.authorize_route(proposal):
                raise ValueError("Approval required")
            if not self.routing_table or proposal.desired not in (0, 1):
                raise ValueError("Invalid upstream routing target")
            return "routing"
        raise ValueError(f"Denied action {proposal.action} on {proposal.target}")

    def claim_fence(self, target: str, fencing_token: int) -> None:
        """Reject stale worker fencing tokens before dispatching an external mutation."""
        if fencing_token < 1:
            raise ValueError("Fencing token must be positive")
        try:
            self.dynamodb.put_item(
                TableName=self.receipts_table,
                Item=_encode(pk="LOCK#" + target, sk="FENCE", token=fencing_token),
                ConditionExpression="attribute_not_exists(pk) OR #tok < :tok",
                ExpressionAttributeNames={"#tok": "token"},
                ExpressionAttributeValues={":tok": {"N": str(fencing_token)}},
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ValueError("Stale fencing token") from exc
            raise

    def execute_action(
        self,
        action_id: str,
        proposal: Proposal,
        *,
        fencing_token: int,
        now: datetime | None = None,
    ) -> ActionReceipt:
        """Validate fence, preconditions and idempotency, apply once and record receipt."""
        if not action_id.strip():
            raise ValueError("action_id is required")
        existing = self._get_receipt(action_id)
        if existing is not None:
            if (existing.target, existing.action, existing.desired) != (proposal.target, proposal.action, proposal.desired):
                raise ValueError("Action ID conflicts with receipt")
            return existing
        resource = self._validate_proposal(proposal)
        self.claim_fence(proposal.target, fencing_token)
        if proposal.action == "switch_upstream":
            try:
                self.dynamodb.update_item(
                    TableName=self.routing_table,
                    Key=_encode(pk="ROUTE#payment", sk="CURRENT"),
                    ConditionExpression="attribute_not_exists(pk) OR #gen = :gen" if proposal.generation == 0 else "#gen = :gen",
                    UpdateExpression="SET upstream = :up, #gen = :next_gen",
                    ExpressionAttributeNames={"#gen": "generation"},
                    ExpressionAttributeValues={
                        ":gen": {"N": str(proposal.generation)},
                        ":next_gen": {"N": str(proposal.generation + 1)},
                        ":up": {"S": "standby" if proposal.desired == 1 else "primary"},
                    },
                )
            except ClientError as exc:
                if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                    raise ValueError("Stale routing generation") from exc
                raise
        else:
            self.ecs.update_service(
                cluster=self.cluster,
                service=resource,
                desiredCount=proposal.desired,
            )
        stamp = (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="seconds")
        receipt = ActionReceipt(
            action_id=action_id,
            status="applied",
            target=proposal.target,
            action=proposal.action,
            desired=proposal.desired,
            recorded_at=stamp,
        )
        self._put_receipt(receipt)
        return receipt

    def reconcile(self, action_id: str, proposal: Proposal, now: datetime | None = None) -> ActionReceipt:
        """Inspect actual AWS state after an uncertain timeout and record the reconciled receipt."""
        existing = self._get_receipt(action_id)
        if existing is not None:
            if (existing.target, existing.action, existing.desired) != (proposal.target, proposal.action, proposal.desired):
                raise ValueError("Action ID conflicts with receipt")
            return existing
        stamp = (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="seconds")
        if proposal.action == "switch_upstream":
            resp = self.dynamodb.get_item(
                TableName=self.routing_table,
                Key=_encode(pk="ROUTE#payment", sk="CURRENT"),
                ConsistentRead=True,
            )
            row = _decode(resp.get("Item") or {})
            expected_up = "standby" if proposal.desired == 1 else "primary"
            status = "applied" if (row.get("upstream") == expected_up
                and row.get("generation") == proposal.generation + 1) else "unknown"
        else:
            _svc, desired, _running, _gen = self._describe_ecs(proposal.target)
            status = "applied" if desired == proposal.desired else "unknown"
        receipt = ActionReceipt(
            action_id=action_id,
            status=status,
            target=proposal.target,
            action=proposal.action,
            desired=proposal.desired,
            recorded_at=stamp,
        )
        self._put_receipt(receipt)
        return receipt

    def apply(self, proposal: Proposal) -> None:
        """Implement the core Actuator port using a deterministic proposal action ID."""
        action_id = f"{proposal.target}:{proposal.action}:{proposal.generation}:{proposal.desired}"
        self.execute_action(action_id, proposal, fencing_token=time.time_ns())
