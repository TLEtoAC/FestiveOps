"""Lab operator | Loopback dashboard for the disposable AWS sale and intake stacks."""

import asyncio
import json
import os
import re
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.httpsession import URLLib3Session
from botocore.exceptions import ClientError

from festiveops.adapters.aws_observer import checkout_queries, sanitize_log_line
from festiveops.adapters.sale_investigate import investigate

from .intake_deploy import DEPLOY, REGION, STACK, assume
from .operator import FAULTS, authorize, operate, outputs, settings

HOST = "127.0.0.1:8194"
DEMO = Path(__file__).resolve().parents[1] / "demo"
lock = threading.Lock()
analysis_lock = threading.Lock()
job = "Ready"


def samples(cw, out, created, end):
    """Read closed minutes belonging to this deployment, preserving data gaps."""
    queries = checkout_queries(out["MetricNamespace"], out["AlbDimension"], out["ClusterName"],
                               out["CheckoutService"], dependencies=True)
    start = max(end - timedelta(minutes=30), created.replace(second=0, microsecond=0) + timedelta(minutes=1))
    if start >= end:
        return []
    result = cw.get_metric_data(MetricDataQueries=queries, StartTime=start, EndTime=end)
    data = {}
    for metric in result["MetricDataResults"]:
        if metric["StatusCode"] != "Complete":
            raise ValueError("Incomplete CloudWatch response")
        for t, value in zip(metric["Timestamps"], metric["Values"], strict=True):
            data.setdefault(t, {})[metric["Id"]] = value
    return [dict(utc=t.astimezone(UTC).isoformat(), **row) for t, row in sorted(data.items())
            if row.get("attempted") and row.get("heartbeat") == 1 and row.get("probesuccess") in (0, 1)
            and row.get("completed", -1) + row.get("failed", -1) == row["attempted"]
            and {"p95", "cpu", "completed", "failed"} <= row.keys()]


def _intake(cf):
    try:
        return cf.describe_stacks(StackName=STACK)["Stacks"][0]
    except ClientError as exc:
        error = exc.response["Error"]
        if error["Code"] == "ValidationError" and "does not exist" in error["Message"]:
            return None
        raise


def incidents(session, stack, created):
    """Discover incident keys and read the signed operator API, returning only display fields."""
    out = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
    if not re.fullmatch(r"https://[a-z0-9]+\.execute-api\.ap-south-1\.amazonaws\.com", out["Endpoint"]):
        raise ValueError("Unexpected operator endpoint")
    table = session.client("dynamodb")
    keys = table.scan(TableName=out["TableName"], Select="SPECIFIC_ATTRIBUTES",
                      ProjectionExpression="pk, sk", Limit=500)
    ids = [r["pk"]["S"].split("#")[1] for r in keys["Items"] if r["sk"]["S"] == "META"]
    if keys.get("LastEvaluatedKey") or not all(re.fullmatch("[0-9a-f]{64}", key) for key in ids):
        raise ValueError("Incomplete or invalid incident index")
    if not ids:
        return []
    creds = assume(session, os.environ["LAB_ACCOUNT"], DEPLOY).get_credentials().get_frozen_credentials()
    http = URLLib3Session(timeout=8)
    items = []
    for key in ids:
        request = AWSRequest(method="GET", url=out["Endpoint"] + "/v1/incidents/" + key)
        SigV4Auth(creds, "execute-api", REGION).add_auth(request)
        response = http.send(request.prepare())
        if response.status_code != 200:
            raise RuntimeError("Operator API unavailable")
        meta = json.loads(response.content)
        if datetime.fromisoformat(meta["started_at"]) < created:
            continue
        progress = meta.get("progress", {})
        proposal = progress.get("proposal", {})
        items.append(dict(start=meta["started_at"], status=meta["status"],
                          action=proposal.get("action"), desired=proposal.get("desired"),
                          explanation=sanitize_log_line(proposal.get("reasoning", "")),
                          **{k: progress.get(k) for k in ("mode", "model", "changes", "passes", "reason")}))
    return sorted(items, key=lambda i: i["start"], reverse=True)


def snapshot():
    """Fetch AWS state with the local operator identity and isolate intake failures."""
    session = boto3.Session(region_name=REGION)
    cf = session.client("cloudformation")
    stack = cf.describe_stacks(StackName=settings().stack)["Stacks"][0]
    out = outputs(stack, os.environ["LAB_OWNER"])
    created = stack["CreationTime"]
    ecs, cw = session.client("ecs"), session.client("cloudwatch")
    cluster = out["ClusterName"]
    service, = ecs.describe_services(cluster=cluster, services=[out["CheckoutService"]])["services"]
    active = bool(ecs.list_tasks(cluster=cluster, startedBy="festiveops-lab")["taskArns"])
    names = {out[k + "AlarmName"]: k for k in ("Latency", "CPU", "Errors")}
    alarms = cw.describe_alarms(AlarmNames=list(names))["MetricAlarms"]
    end = datetime.now(UTC).replace(second=0, microsecond=0)
    rows = samples(cw, out, created, end)
    reset_allowed = False
    try:
        intake = _intake(cf)
        reset_allowed = intake is None
        events = incidents(session, intake, created) if intake else None
    except Exception as exc:
        print("Intake unavailable", type(exc).__name__, flush=True)
        events = None
    return dict(rows=rows, events=events, running=service["runningCount"], desired=service["desiredCount"],
                alarms={names[a["AlarmName"]]: a["StateValue"] for a in alarms},
                active=active or lock.locked(), resetAllowed=reset_allowed, job=job, utc=end.isoformat())


def diagnose(rows):
    """Ask the configured read-only investigator about fresh consecutive AWS measurements."""
    if len(rows) < 4 or datetime.now(UTC) - datetime.fromisoformat(rows[-1]["utc"]) > timedelta(minutes=4):
        raise ValueError("Waiting for four fresh samples")
    series = {key: {r["utc"][11:16]: r[key] for r in rows[-4:]}
              for key in ("attempted", "completed", "failed", "probesuccess", "heartbeat", "cpu", "p95")}
    series["targetresponsetime"] = series.pop("p95")
    if (os.environ.get("LLM_MODEL") != "qwen/qwen3.8-27b" or os.environ.get("LLM_PROVIDER") != "compatible"
            or os.environ.get("LLM_BASE_URL", "").rstrip("/") != "https://api.groq.com/openai/v1"
            or os.environ.get("LLM_RESPONSE_MODEL", os.environ["LLM_MODEL"]) != os.environ["LLM_MODEL"]):
        raise ValueError("Expected Qwen on Groq")
    end = rows[-1]["utc"]
    evidence = dict(dateUTC=end[:10], series=series)
    result = asyncio.run(investigate(evidence, end[11:16], os.environ))
    return dict(model=result["model"], diagnosis=result["diagnosis"], row=rows[-4:][result["minute_index"] - 1])


def launch(action, users):
    """Serialize the same guarded workflows used by the command line."""
    global job
    if action not in (*FAULTS, "baseline", "demo-reset"):
        raise ValueError("Invalid operation")
    if action == "surge" and (type(users) is not int or not settings().baseline_users < users <= settings().surge_users):
        raise ValueError("Invalid load")
    if action == "demo-reset" and _intake(boto3.Session(region_name=REGION).client("cloudformation")):
        raise ValueError("Drain the intake stack before resetting")
    if not lock.acquire(False):
        raise ValueError("Busy")
    label = f"{action} · {users} users" if action == "surge" else action

    def _run():
        global job
        try:
            env = dict(os.environ, LAB_SURGE_USERS=str(users), LAB_EXTENDED_TRIAL="yes" if action in FAULTS else "no")
            operate("inject" if action in FAULTS else action, action, env)
            job = label + " finished"
        except Exception as exc:
            job = label + " stopped · check terminal before retrying"
            print(exc, flush=True)
        finally:
            lock.release()

    job = label + " in progress"
    threading.Thread(target=_run, daemon=False).start()


class Dashboard(BaseHTTPRequestHandler):
    """Expose only known assets and same-origin operations on loopback."""

    def _send(self, status, data, kind="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        """Serve the operator pages and a read-only snapshot."""
        if self.headers.get("Host") != HOST:
            return self._send(403, {})
        name = "live.html" if self.path == "/" else self.path[1:]
        if name in ("live.html", "index.html", "simulator.html"):
            return self._send(200, (DEMO / name).read_bytes(), "text/html; charset=utf-8")
        if self.path != "/api/state" or self.headers.get("X-Lab") != "1":
            return self._send(404, {})
        try:
            self._send(200, snapshot())
        except Exception as exc:
            print(type(exc).__name__, flush=True)
            self._send(503, {})

    def do_POST(self):
        """Reject cross-site requests, arbitrary AWS operations and overlapping jobs."""
        if (self.headers.get("Host") != HOST or self.headers.get("Origin") != "http://" + HOST
                or self.headers.get("X-Lab") != "1" or self.path != "/api/run"):
            return self._send(403, {})
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 128:
                raise ValueError("Invalid body")
            body = json.loads(self.rfile.read(size))
            if body["action"] == "diagnose":
                if not analysis_lock.acquire(False):
                    raise ValueError("Busy")
                try:
                    result = diagnose(snapshot()["rows"])
                finally:
                    analysis_lock.release()
                return self._send(200, result)
            launch(body["action"], body.get("users"))
            self._send(202, {})
        except Exception as exc:
            print(type(exc).__name__, flush=True)
            self._send(409, {})


if __name__ == "__main__":
    authorize(os.environ, settings().stack, datetime.now(UTC))
    if (os.environ["LAB_REGION"] != REGION or
            boto3.Session(region_name=REGION).client("sts").get_caller_identity()["Account"] != os.environ["LAB_ACCOUNT"]):
        raise SystemExit("Unexpected AWS account or region")
    print("http://" + HOST, flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8194), Dashboard).serve_forever()
