"""Phase 6 | Verify isolated actuator bounds, idempotency, fencing and reconciliation."""

from festiveops.adapters.aws_observer import generation
from datetime import UTC, datetime

from botocore.exceptions import ClientError

from actuator.handler import handle_invocation
from festiveops.adapters.aws_actuator import AwsSaleActuator
from festiveops.core.contracts import Proposal


class _FakeECS:
    def __init__(self, services):
        self.services = services
        self.updates = []

    def describe_services(self, **_kwargs):
        """Return configured ECS service snapshots."""
        return {"services": [self.services[name] for name in _kwargs["services"] if name in self.services]}

    def update_service(self, **kwargs):
        """Record service update and apply new desiredCount."""
        self.updates.append(kwargs)
        self.services[kwargs["service"]]["desiredCount"] = kwargs["desiredCount"]
        return {"service": self.services[kwargs["service"]]}


class _FakeDDB:
    def __init__(self):
        self.rows = {}

    def get_item(self, **kwargs):
        """Return stored item by composite key."""
        key = (kwargs["Key"]["pk"]["S"], kwargs["Key"]["sk"]["S"])
        row = self.rows.get(key)
        return {"Item": dict(row)} if row else {}

    def put_item(self, **kwargs):
        """Enforce attribute_not_exists or monotonic fencing token condition."""
        item = kwargs["Item"]
        key = (item["pk"]["S"], item["sk"]["S"])
        existing = self.rows.get(key)
        cond = kwargs.get("ConditionExpression", "")
        if cond == "attribute_not_exists(pk)" and existing is not None:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        if "#tok < :tok" in cond and existing is not None:
            if int(existing["token"]["N"]) >= int(kwargs["ExpressionAttributeValues"][":tok"]["N"]):
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        self.rows[key] = dict(item)

    def update_item(self, **kwargs):
        """Enforce routing generation check on conditional update."""
        key = (kwargs["Key"]["pk"]["S"], kwargs["Key"]["sk"]["S"])
        existing = self.rows.get(key)
        expected = kwargs["ExpressionAttributeValues"][":gen"]["N"]
        if not existing or existing["generation"]["N"] != expected:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
        existing["generation"] = kwargs["ExpressionAttributeValues"][":next_gen"]
        existing["upstream"] = kwargs["ExpressionAttributeValues"][":up"]


def _actuator(ecs, ddb):
    return AwsSaleActuator(
        ecs,
        ddb,
        cluster="sale-cluster",
        services={"checkout": "checkout-svc", "payment": "payment-svc"},
        receipts_table="receipts",
        routing_table="routing",
    )


def test_actuator_scales_once_and_rejects_stale_or_oversized():
    """Execute 1->2 once, cache duplicate action_id and reject 4 replicas or stale fence."""
    ecs = _FakeECS({
        "checkout-svc": {"serviceName": "checkout-svc", "desiredCount": 1, "runningCount": 1, "deployments": [{"id": "d1"}]},
        "payment-svc": {"serviceName": "payment-svc", "desiredCount": 1, "runningCount": 1, "deployments": [{"id": "d1"}]},
    })
    ddb = _FakeDDB()
    act = _actuator(ecs, ddb)
    now = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)

    prop = Proposal(target="checkout", action="set_replicas", desired=2, generation=generation(ecs.services["checkout-svc"]),
                    evidence_ids=("obs-1",), reason="saturation")
    r1 = act.execute_action("act-1", prop, fencing_token=2, now=now)
    r2 = act.execute_action("act-1", prop, fencing_token=2, now=now)
    assert r1 == r2 and r1.status == "applied" and len(ecs.updates) == 1

    # Stale fencing token returns 409 via Lambda handler.
    bad_fence = handle_invocation({"action_id": "act-2", "fencing_token": 1, "proposal": prop.model_dump(mode="json")}, act)
    assert bad_fence["statusCode"] == 409

    # Over-cap desired=4 is rejected.
    too_big = Proposal(target="checkout", action="set_replicas", desired=4, generation=1,
                       evidence_ids=("obs-1",), reason="guess")
    bad_cap = handle_invocation({"action_id": "act-3", "fencing_token": 3, "proposal": too_big.model_dump(mode="json")}, act)
    assert bad_cap["statusCode"] == 409


def test_actuator_restores_payment_switches_route_and_reconciles():
    """Verify payment restore preconditions, conditional routing and crash reconciliation."""
    ecs = _FakeECS({
        "checkout-svc": {"serviceName": "checkout-svc", "desiredCount": 2, "runningCount": 2, "deployments": [{"id": "d1"}]},
        "payment-svc": {"serviceName": "payment-svc", "desiredCount": 0, "runningCount": 0, "deployments": [{"id": "d1"}]},
    })
    ddb = _FakeDDB()
    ddb.rows[("ROUTE#payment", "CURRENT")] = {"pk": {"S": "ROUTE#payment"}, "sk": {"S": "CURRENT"},
                                             "generation": {"N": "1"}, "upstream": {"S": "primary"}}
    act = _actuator(ecs, ddb)

    restore = Proposal(target="payment", action="restore_payment_capacity", desired=1, generation=generation(ecs.services["payment-svc"]),
                       evidence_ids=("obs-1",), reason="zero_tasks")
    res = handle_invocation({"action_id": "act-pay", "fencing_token": 1, "proposal": restore.model_dump(mode="json")}, act)
    assert res["statusCode"] == 200 and ecs.services["payment-svc"]["desiredCount"] == 1

    route = Proposal(target="payment", action="switch_upstream", desired=1, generation=1,
                     evidence_ids=("obs-2",), reason="slow_primary")
    sw = handle_invocation({"action_id": "act-route", "fencing_token": 2, "proposal": route.model_dump(mode="json")}, act)
    assert sw["statusCode"] == 409
    act.authorize_route = lambda proposal: proposal == route
    sw = handle_invocation({"action_id": "act-route", "fencing_token": 2, "proposal": route.model_dump(mode="json")}, act)
    assert sw["statusCode"] == 200 and ddb.rows[("ROUTE#payment", "CURRENT")]["upstream"]["S"] == "standby"

    # Simulate timeout after checkout scaled to 2 without receipt write: reconcile observes desired=2.
    reconcile_prop = Proposal(target="checkout", action="set_replicas", desired=2, generation=generation(ecs.services["checkout-svc"]),
                              evidence_ids=("obs-3",), reason="saturation")
    rec = handle_invocation({"action_id": "act-lost", "fencing_token": 3, "mode": "reconcile",
                             "proposal": reconcile_prop.model_dump(mode="json")}, act)
    assert rec["statusCode"] == 200 and rec["body"]["status"] == "applied"
