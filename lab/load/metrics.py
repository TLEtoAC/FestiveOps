"""Observability | Validate the load target and aggregate finished checkouts by UTC minute."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Mapping
from uuid import uuid4

_INTERNAL = re.compile(
    r"http://internal-[a-zA-Z0-9-]{1,32}-[0-9]{1,10}"
    r"\.[a-z]{2}(?:-[a-z]+)+-[0-9]+\.elb\.amazonaws\.com(?::80)?/?"
)


@dataclass(frozen=True)
class Config:
    """Immutable settings for a single synthetic Fargate load task."""

    url: str
    namespace: str
    lab: str
    users: int
    spawn_rate: float
    seconds: int

    @classmethod
    def parse(cls, env: Mapping[str, str]) -> "Config":
        """Validate process settings before traffic. Raise KeyError or ValueError on bad input."""
        url = env["CHECKOUT_URL"]
        if not _INTERNAL.fullmatch(url):
            raise ValueError("CHECKOUT_URL must identify the internal lab ALB on HTTP port 80")
        namespace, lab = env["METRIC_NAMESPACE"], env["LAB_ID"]
        if namespace.startswith("AWS/") or not re.fullmatch(r"[A-Za-z0-9_./-]{1,255}", namespace):
            raise ValueError("Invalid METRIC_NAMESPACE")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,255}", lab):
            raise ValueError("Invalid LAB_ID")
        users, rate, seconds = int(env["USERS"]), float(env["SPAWN_RATE"]), int(env["RUN_SECONDS"])
        if not (1 <= users <= 500 and 0 < rate <= 500 and 1 <= seconds <= 3600):
            raise ValueError("Load settings exceed the lab safety limits")
        return cls(url.rstrip("/"), namespace, lab, users, rate, seconds)


def checkout(client, url: str) -> bool:
    """POST one synthetic order using a task-local session. Return true only on HTTP 200.

    No redirects or retries. Requests transport errors subclass OSError.
    Locust may instead return a synthetic response with status zero.
    """
    try:
        response = client.post(
            url + "/checkout",
            headers={"Idempotency-Key": str(uuid4())},
            timeout=5,
            allow_redirects=False,
        )
        return response.status_code == 200
    except OSError:
        return False


@dataclass
class Window:
    """Completed outcomes for one UTC minute, mutated by cooperative users without yielding."""

    completed: int = 0
    failed: int = 0
    probe: bool | None = None
    probe_ms: float | None = None
    dependencies: dict | None = None

    def record(self, success: bool) -> None:
        """Count one returned customer attempt atomically on the single gevent thread."""
        if success:
            self.completed += 1
        else:
            self.failed += 1

    def data(self, start: int, lab: str) -> list[dict]:
        """Return CloudWatch samples for a closed UTC minute given aligned Unix seconds.

        Reject an unaligned period. Omit missing probe observations instead of
        inferring success. Customer totals exclude the independent probe.
        """
        if start % 60:
            raise ValueError("Unaligned UTC minute")
        counts = {
            "Attempted": self.completed + self.failed,
            "Completed": self.completed,
            "Failed": self.failed,
            "Heartbeat": 1,
        }
        if self.probe is not None:
            counts["ProbeSuccess"] = int(self.probe)
        if self.dependencies:
            for key in ("Primary", "Standby"):
                if type(self.dependencies.get(key)) is bool:
                    counts[key + "Healthy"] = int(self.dependencies[key])
        result = [
            {
                "MetricName": name,
                "Timestamp": datetime.fromtimestamp(start, UTC),
                "Dimensions": [{"Name": "LabId", "Value": lab}],
                "Value": value,
                "Unit": "Count",
            }
            for name, value in counts.items()
        ]

        if self.probe_ms is not None:
            result.append(dict(result[0], MetricName="ProbeLatency", Value=self.probe_ms, Unit="Milliseconds"))
        return result

    def healthy(self) -> bool:
        """Require at least 100 purchases, no failures and a successful probe."""
        return self.completed >= 100 and self.failed == 0 and self.probe is True


def baseline_healthy(first: int, current: int, published: list[tuple[int, Window]]) -> bool:
    """Check all full minutes between the startup and trailing partial minutes.

    ALB p95 and published CloudWatch samples still require independent verification.
    """
    expected = range(first + 60, current, 60)
    return (
        first % 60 == current % 60 == 0
        and len(published) == len(expected) >= 3
        and all(start == minute and window.healthy()
                for minute, (start, window) in zip(expected, published, strict=True))
    )
