"""Phase 5 | Read-only AWS telemetry observer for CloudWatch metrics, logs and ECS state."""

import hashlib
import math
import re
from datetime import UTC, datetime, timedelta

from festiveops.core.contracts import Observation

_REDACT = re.compile(
    r"arn:aws[\w-]*:[^\s,\"']+|(?<!\d)\d{12}(?!\d)|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    r"|Bearer\s+[A-Za-z0-9._-]+",
    re.IGNORECASE,
)


def sanitize_log_line(text: str, max_len: int = 240) -> str:
    """Redact credentials, ARNs and account numbers and bound untrusted log lines."""
    cleaned = _REDACT.sub("[redacted]", text).replace("\r", " ").replace("\n", " ")
    return cleaned[:max_len]


def generation(svc):
    """Bind proposals to the deployment, task revision and observed desired count."""
    ids = sorted(d["id"] for d in svc["deployments"])
    if not ids:
        raise ValueError("Missing ECS deployment")
    state = (ids, svc.get("taskDefinition"), svc["desiredCount"])
    return int.from_bytes(hashlib.sha256(repr(state).encode()).digest()[:7], "big")


def read_ecs_service(ecs, cluster: str, service: str) -> dict:
    """Read current desired, running and generation counts for one ECS service."""
    response = ecs.describe_services(cluster=cluster, services=[service])
    services = response.get("services") or []
    if len(services) != 1:
        raise ValueError(f"Expected one ECS service for {service}")
    svc = services[0]
    return {
        "service": svc["serviceName"],
        "desired": int(svc["desiredCount"]),
        "running": int(svc["runningCount"]),
        "pending": int(svc.get("pendingCount", 0)),
        "generation": generation(svc),
        "task_definition": svc.get("taskDefinition", ""),
    }


def read_recent_logs(logs, log_group: str, start_ms: int, end_ms: int, limit: int = 20) -> list[dict]:
    """Fetch a bounded, redacted window of CloudWatch log events."""
    if start_ms >= end_ms or limit < 1 or limit > 50:
        raise ValueError("Invalid log query range or limit")
    resp = logs.filter_log_events(
        logGroupName=log_group,
        startTime=start_ms,
        endTime=end_ms,
        limit=limit,
    )
    events = []
    for item in resp.get("events", [])[:limit]:
        events.append({
            "timestamp": int(item["timestamp"]),
            "message": sanitize_log_line(str(item.get("message", ""))),
        })
    return events


def checkout_queries(namespace, alb_dimension, ecs_cluster, ecs_service, window_seconds=60, *, dependencies=False):
    """Share CloudWatch query definitions between the observer and the operator dashboard."""
    dimension = [{"Name": "LabId", "Value": namespace.split("/")[-1]}]
    queries = [
        {"Id": "attempted", "MetricStat": {"Metric": {"Namespace": namespace, "MetricName": "Attempted", "Dimensions": dimension},
                                           "Period": window_seconds, "Stat": "Sum"}},
        {"Id": "failed", "MetricStat": {"Metric": {"Namespace": namespace, "MetricName": "Failed", "Dimensions": dimension},
                                        "Period": window_seconds, "Stat": "Sum"}},
        *[{"Id": name.lower(), "MetricStat": {"Metric": {"Namespace": namespace,
           "MetricName": name, "Dimensions": dimension}, "Period": window_seconds, "Stat": "Sum"}}
          for name in ("ProbeSuccess", "Heartbeat", "Completed")],
        {"Id": "p95", "MetricStat": {"Metric": {"Namespace": "AWS/ApplicationELB", "MetricName": "TargetResponseTime",
                                                "Dimensions": [{"Name": "LoadBalancer", "Value": alb_dimension}]},
                                     "Period": window_seconds, "Stat": "p95"}},
        {"Id": "cpu", "MetricStat": {"Metric": {"Namespace": "AWS/ECS", "MetricName": "CPUUtilization",
                                                "Dimensions": [{"Name": "ClusterName", "Value": ecs_cluster},
                                                               {"Name": "ServiceName", "Value": ecs_service}]},
                                     "Period": window_seconds, "Stat": "Average"}},
    ]
    if dependencies:
        for name in ("PrimaryHealthy", "StandbyHealthy"):
            queries.append({"Id": name.lower(), "MetricStat": {"Metric": {"Namespace": namespace,
                "MetricName": name, "Dimensions": dimension}, "Period": window_seconds, "Stat": "Minimum"}})
        queries.append({"Id": "memory", "MetricStat": {"Metric": {
            "Namespace": "AWS/ECS", "MetricName": "MemoryUtilization",
            "Dimensions": [{"Name": "ClusterName", "Value": ecs_cluster},
                           {"Name": "ServiceName", "Value": ecs_service}]},
            "Period": window_seconds, "Stat": "Maximum"}})
    return queries


def read_checkout_metrics(cloudwatch, namespace: str, alb_dimension: str, ecs_cluster: str,
                          ecs_service: str, end_utc: datetime, window_seconds: int = 60, *, dependencies=False) -> dict:
    """Query one complete UTC window of checkout metrics, converting p95 seconds to ms."""
    if end_utc.utcoffset() is None or window_seconds < 60 or window_seconds % 60 != 0:
        raise ValueError("Expected timezone-aware UTC end and whole-minute window")
    end = end_utc.astimezone(UTC).replace(second=0, microsecond=0)
    start = end - timedelta(seconds=window_seconds)
    queries = checkout_queries(namespace, alb_dimension, ecs_cluster, ecs_service,
                               window_seconds, dependencies=dependencies)
    response = cloudwatch.get_metric_data(MetricDataQueries=queries, StartTime=start, EndTime=end)
    for row in response.get("MetricDataResults", []):
        if row.get("StatusCode", "Complete") != "Complete" or row.get("Timestamps", [start]) != [start]:
            raise ValueError("Incomplete or stale sample")
    by_id = {row["Id"]: row.get("Values", []) for row in response.get("MetricDataResults", [])}
    parsed = {}
    for key in ("attempted", "failed", "p95", "cpu", "probesuccess", "heartbeat", "completed"):
        vals = by_id.get(key) or []
        if len(vals) != 1 or not math.isfinite(vals[0]) or vals[0] < 0:
            raise ValueError(f"Missing or invalid {key} sample")
        parsed[key] = float(vals[0])
    if (parsed["probesuccess"] not in (0, 1) or parsed["heartbeat"] != 1 or parsed["completed"] + parsed["failed"] != parsed["attempted"]
            or any(not parsed[k].is_integer() for k in ("attempted", "completed", "failed"))):
        raise ValueError("Invalid customer counters")
    extra = {}
    if dependencies:
        for key in ("primaryhealthy", "standbyhealthy", "memory"):
            values = by_id.get(key, [])
            if len(values) != 1 or not math.isfinite(values[0]) or values[0] < 0:
                raise ValueError("Incomplete dependency evidence")
            if key.endswith("healthy") and values[0] not in (0, 1):
                raise ValueError("Invalid dependency probe")
            extra[key] = values[0]
    return {
        **extra,
        "probe": parsed["probesuccess"] == 1,
        "attempted": int(parsed["attempted"]),
        "failed": int(parsed["failed"]),
        "p95_ms": math.ceil(parsed["p95"] * 1000),
        "cpu_percent": parsed["cpu"],
    }


class AwsSaleObserver:
    """Implement the core Observer port over live CloudWatch and ECS clients."""

    def __init__(
        self,
        cloudwatch,
        ecs,
        *,
        target: str = "checkout",
        namespace: str = "FestiveOps/FestiveOps-Sale",
        alb_dimension: str = "",
        cluster: str = "",
        service: str = "",
        origin_utc: datetime | None = None,
        window_seconds: int = 60,
    ):
        """Bind read-only AWS clients and resource identifiers."""
        self.cloudwatch = cloudwatch
        self.ecs = ecs
        self.target = target
        self.namespace = namespace
        self.alb_dimension = alb_dimension
        self.cluster = cluster
        self.service = service
        self.origin_utc = (origin_utc or datetime.now(UTC)).astimezone(UTC)
        self.window_seconds = window_seconds

    def read(self, tool: str, now: int, evidence_id: str) -> Observation:
        """Read one typed Observation at virtual offset now or raise ValueError."""
        if tool != "read_checkout" or now < 0:
            raise ValueError(f"Unsupported observer tool: {tool}")
        at_utc = self.origin_utc + timedelta(seconds=now)
        metrics = read_checkout_metrics(
            self.cloudwatch,
            self.namespace,
            self.alb_dimension,
            self.cluster,
            self.service,
            at_utc,
            self.window_seconds,
        )
        svc = read_ecs_service(self.ecs, self.cluster, self.service)
        return Observation(
            id=evidence_id,
            at=now,
            value=metrics["p95_ms"],
            capacity=svc["running"],
            generation=svc["generation"],
            unit="ms", attempted=metrics["attempted"], failed=metrics["failed"],
            cpu_percent=metrics["cpu_percent"], probe=metrics["probe"],
        )
