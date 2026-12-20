"""Scheduled sale worker and separate, serial actuator Lambda entry points."""

import json
import os
import time
from datetime import UTC, datetime
from itertools import islice

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from .adapters.aws_actuator import AwsSaleActuator
from .adapters.aws_observer import generation, read_checkout_metrics
from .adapters.dynamo_intake import DynamoIntake, _encode
from .adapters.sale_loop import advance, digest, matches, result, versions
from .core.contracts import Proposal
from .intake import normalize

ENV = os.environ
FINAL = ("ESCALATED", "STOPPED", "RESOLVED")


def _client(name, timeout=5):
    return boto3.client(name, config=Config(connect_timeout=2, read_timeout=timeout,
                                           retries={"total_max_attempts": 1}))


def _snapshot(db, now):
    # Allow a full publication interval for ECS metrics in the Mumbai lab.
    end = (now - 65) // 60 * 60
    names = [ENV[k + "_SERVICE"] for k in ("CHECKOUT", "PAYMENT", "STANDBY")]
    cluster = ENV["ECS_CLUSTER"]
    services = _client("ecs").describe_services(cluster=cluster, services=names)["services"]
    lookup = {v["serviceName"]: v for v in services}
    checkout, primary, standby = [lookup[name] for name in names]
    stable = all(len(v["deployments"]) == 1 and v["deployments"][0]["rolloutState"] == "COMPLETED"
                 and not v["pendingCount"] and v["runningCount"] == v["desiredCount"] for v in services)
    targets = _client("elbv2").describe_target_health(TargetGroupArn=ENV["TARGETS"])["TargetHealthDescriptions"]
    ready = len(targets) == checkout["desiredCount"] > 0 and all(
        t["TargetHealth"]["State"] == "healthy" for t in targets)
    route = DynamoIntake(db, ENV["ROUTING_TABLE"])._read("ROUTE#payment", "CURRENT")
    f = read_checkout_metrics(_client("cloudwatch"), "FestiveOps/FestiveOps-Sale", ENV["ALB"],
        cluster, names[0], datetime.fromtimestamp(end, UTC), dependencies=True)
    return f | dict(at=end - 60, stable=stable, ready=ready and stable,
        capacity=checkout["desiredCount"], primary=primary["desiredCount"], standby=standby["desiredCount"],
        checkout_version=generation(checkout), primary_version=generation(primary),
        standby_version=generation(standby), route=route.get("upstream", "primary"),
        route_version=int(route.get("generation", 0)), maintenance=ENV.get("MAINTENANCE", "true") != "false")


def _load(store, incident):
    meta = store.get_incident(incident)
    state = json.loads(meta.get("checkpoint", "{}"))
    state.update({k: v for k, v in meta.items() if k.startswith("approval_")})
    state["status"] = meta["status"]
    state["deadline"] = int(datetime.fromisoformat(meta["started_at"]).timestamp()) + 900
    return meta, state


def _save(store, job, meta, state, now):
    """Atomically checkpoint, audit and move the due index. Reject stale owners."""
    inc = job["incident_id"]
    version = meta["version"]
    pk = "INCIDENT#" + inc
    updated = dict(meta, pk=pk, sk="META", version=version + 1, status=state["status"],
                   checkpoint=json.dumps(state, separators=(",", ":")))
    if "approval_digest" not in state:
        updated.pop("approval_digest", None)
    if "approval_digest" in state:
        updated["approval_digest"] = state["approval_digest"]
    put = dict(TableName=store.table, Item=_encode(**updated), ConditionExpression="#v = :v",
               ExpressionAttributeNames={"#v": "version"}, ExpressionAttributeValues={":v": {"N": str(version)}})
    values = {":inc": {"S": inc}, ":ts": {"S": job["timestamp"]}}
    expression = "REMOVE due_pk, due_at"
    if state["status"] not in FINAL:
        expression = "SET due_at = :next"
        values[":next"] = {"N": str(now + 30)}
    head = dict(TableName=store.table, Key=_encode(pk="ALARM#" + job["alarm_arn"], sk="LATEST"),
                ConditionExpression="incident_id = :inc AND #ts = :ts", UpdateExpression=expression,
                ExpressionAttributeNames={"#ts": "timestamp"}, ExpressionAttributeValues=values)
    stamp = datetime.fromtimestamp(now, UTC).isoformat(timespec="microseconds")
    audit = store._put(dict(pk=pk, sk=f"AT#{stamp}#{version:06}", timestamp=stamp,
        status=state["status"], reason=state.get("reason", "scheduled"), mode=state["mode"],
        evidence=state.get("evidence", {}).get("id", ""), action_id=state.get("action_id", "")))
    writes = [{"Put": put}, {"Update": head}, {"Put": audit}]
    if state["status"] in FINAL and meta["status"] not in FINAL:
        writes.append({"Put": store._put(dict(pk="HISTORY#checkout", sk=f"{stamp}#{inc}",
            outcome=state["status"], changes=state.get("changes", 0)))})
    store.client.transact_write_items(TransactItems=writes)
    return updated


def _dispatch(incident, state, reconcile):
    payload = json.dumps(dict(incident=incident, action_id=state["action_id"], reconcile=reconcile))
    response = _client("lambda", 25).invoke(FunctionName=ENV["ACTUATOR"], Payload=payload.encode())
    if response.get("FunctionError"):
        raise RuntimeError("Unconfirmed effect")
    return json.load(response["Payload"])["status"]


def _tick(store, job, now):
    incident = job["incident_id"]
    meta, s = _load(store, incident)
    mode = ENV.get("MODE", "observe")
    s.setdefault("mode", mode)
    if s["status"] in FINAL:
        if s["status"] == "STOPPED" and s.get("action_id") and s.get("mode") == "execute":
            s["reason"] = "stopped_" + _dispatch(incident, s, True)
        _save(store, job, meta, s, now)
        return
    if mode != s["mode"] or (now >= s["deadline"] and s["status"] != "INTENT"):
        s.update(status="ESCALATED", reason="mode_changed_or_expired")
    elif s["status"] == "INTENT":
        s = result(s, _dispatch(incident, s, True), int(time.time()))
        if now >= s["deadline"]:
            s["status"] = "ESCALATED"
    else:
        try:
            facts = _snapshot(store.client, now)
        except (KeyError, ValueError):
            facts = None
        if "history" not in s:
            rows = store._query(KeyConditionExpression="pk = :pk", ScanIndexForward=False, Limit=3,
                                ExpressionAttributeValues={":pk": {"S": "HISTORY#checkout"}})
            s["history"] = [r["outcome"] for r in islice(rows, 3)]
        provider = None
        try:
            from .adapters.llm.provider import StrandsDecisionProvider
            secret = _client("secretsmanager").get_secret_value(SecretId=ENV["MODEL_SECRET"])
            provider = StrandsDecisionProvider(json.loads(secret["SecretString"]))
            s["provider"] = provider.settings.provider
            s["model"] = provider.settings.model
        except Exception:
            s["provider"] = "unavailable"
        s = advance(incident, s, facts, now, provider, mode)
        if s["status"] == "INTENT":
            meta = _save(store, job, meta, s, now)
            s = result(s, _dispatch(incident, s, False), int(time.time()))
    _save(store, job, meta, s, int(time.time()))


def _reserve(store, job, now):
    """Lease a due pointer for longer than one invocation, including after a crash."""
    try:
        store.client.update_item(TableName=store.table,
            Key=_encode(pk="ALARM#" + job["alarm_arn"], sk="LATEST"),
            ConditionExpression="incident_id = :inc AND due_at = :due AND #ts = :ts AND due_at <= :now",
            UpdateExpression="SET due_at = :until", ExpressionAttributeNames={"#ts": "timestamp"},
            ExpressionAttributeValues={":inc": {"S": job["incident_id"]}, ":ts": {"S": job["timestamp"]},
                ":due": {"N": str(job["due_at"])}, ":now": {"N": str(now)}, ":until": {"N": str(now + 75)}})
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    return True


def scheduled(event, context):
    """Drain committed deliveries, then resume at most one incident per invocation."""
    if int(time.time()) >= int(ENV["EXPIRES"]):
        return
    store = DynamoIntake(_client("dynamodb"), ENV["INCIDENTS_TABLE"])
    queue = _client("sqs")
    url = ENV["QUEUE_URL"]
    registry = dict.fromkeys(json.loads(ENV["ALARMS"]), "checkout")
    for message in queue.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=0).get("Messages", []):
        try:
            alarm = normalize(json.loads(message["Body"]), ENV["ACCOUNT"], registry)
        except (ValueError, KeyError, TypeError):
            continue
        store.ingest(alarm)
        queue.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
    for job in store.due(datetime.now(UTC), limit=5):
        if context.get_remaining_time_in_millis() < 44000:
            break
        now = int(time.time())
        if _reserve(store, job, now):
            _tick(store, job, now)


def _claim_write(db, table, key, target, now):
    """Claim the action and a global write lease longer than the 20s actuator timeout."""
    def _lease(name, seconds):
        return {"Put": dict(TableName=table, Item=_encode(pk="LOCK#" + name, sk="COOLDOWN", until=now + seconds),
            ConditionExpression="attribute_not_exists(pk) OR #until <= :now",
            ExpressionAttributeNames={"#until": "until"}, ExpressionAttributeValues={":now": {"N": str(now)}})}

    db.transact_write_items(TransactItems=[
        {"Put": dict(TableName=table, Item=_encode(pk="ACTION#" + key, sk="CLAIM"),
                     ConditionExpression="attribute_not_exists(pk)")},
        _lease("GLOBAL", 30), _lease(target, 60),
    ])


def actuate(event, context):
    """Read the persisted intent independently. Never trust caller-supplied proposals."""
    db = _client("dynamodb")
    store = DynamoIntake(db, ENV["INCIDENTS_TABLE"])
    inc = event["incident"]
    meta, s = _load(store, inc)
    now = int(time.time())
    key = digest(inc, s["proposal"], s["expires"], s["versions"])
    stopping = event["reconcile"] and s["status"] == "STOPPED"
    if ((not stopping and (s["status"] != "INTENT" or meta.get("stopped_at")))
            or s["mode"] != "execute" or event["action_id"] != key
            or key != s["action_id"] or now >= int(ENV["EXPIRES"])):
        raise ValueError("Invalid authority")
    p = Proposal.model_validate_json(json.dumps(s["proposal"]))
    act = AwsSaleActuator(_client("ecs"), db, cluster=ENV["ECS_CLUSTER"],
        services={"checkout": ENV["CHECKOUT_SERVICE"], "payment": ENV["PAYMENT_SERVICE"]},
        receipts_table=ENV["RECEIPTS_TABLE"], routing_table=ENV["ROUTING_TABLE"])
    if event["reconcile"]:
        if not DynamoIntake(db, ENV["RECEIPTS_TABLE"])._read("ACTION#" + key, "CLAIM"):
            return {"status": "unknown"}
        return {"status": act.reconcile(key, p).status}
    f = _snapshot(db, now)
    if (p.action == "set_replicas" and f["at"] < s.get("after", 0)) or not matches(p, f) or versions(f) != s["versions"] or now >= min(s["expires"], s["deadline"]):
        raise ValueError("Stale intent")
    if p.action == "switch_upstream":
        approved = key if p.desired else s.get("original_action")
        if (not approved or meta.get("approval_digest") != approved or meta.get("approval_decision") != "approve"
                or not meta.get("approval_actor") or (not p.desired and s.get("restore_version") != p.generation)):
            raise ValueError("Approval required")
        proof_store = DynamoIntake(db, ENV["RECEIPTS_TABLE"])
        proof = proof_store._read("APPROVAL#" + approved, "PROOF")
        if (proof.get("incident") != inc or proof.get("actor") != meta["approval_actor"]
                or proof.get("expires") != s["expires"] or (not p.desired and
                    (proof["restore_version"] != p.generation or not act._get_receipt(approved)))):
            raise ValueError("Missing independent approval proof")
        act.authorize_route = lambda proposal: proposal == p
    _claim_write(db, ENV["RECEIPTS_TABLE"], key, p.target, int(time.time()))
    latest = store.get_incident(inc)
    if latest["version"] != meta["version"] or int(time.time()) >= s["expires"]:
        raise ValueError("Authority changed")
    return {"status": act.execute_action(key, p, fencing_token=time.time_ns()).status}
