"""Observability | Drive one internal checkout target and publish only complete UTC minutes."""

from locust import HttpUser, constant_pacing, task
from locust.env import Environment

import json
import os
import time
from collections import defaultdict

import boto3
import gevent
import requests
from botocore.config import Config as ClientConfig

from .metrics import Config, Window, baseline_healthy, checkout


def main() -> None:
    """Run a bounded local Locust runner. Exit nonzero if setup or publishing fails.

    All greenlets share a single thread. Only the coordinator publishes closed
    windows. A failed write aborts the run to avoid duplicate metric sums.
    """
    cfg = Config.parse(os.environ)
    cloudwatch = boto3.client(
        "cloudwatch",
        config=ClientConfig(connect_timeout=3, read_timeout=5, retries={"total_max_attempts": 1}),
    )
    windows = defaultdict(Window)

    class Buyer(HttpUser):
        """Send at most one order per second per user under normal latency."""

        host = cfg.url
        wait_time = constant_pacing(1)

        @task
        def purchase(self):
            """Record a single checkout outcome in its response minute, including timeouts."""
            success = checkout(self.client, "")
            windows[int(time.time()) // 60 * 60].record(success)

    runner = Environment(user_classes=[Buyer]).create_local_runner()
    deadline = time.monotonic() + cfg.seconds
    first = int(time.time()) // 60 * 60
    attempts = 0
    published = []
    runner.start(cfg.users, spawn_rate=cfg.spawn_rate)
    try:
        with requests.Session() as probe:
            probe.trust_env = False
            minute = first
            while time.monotonic() < deadline:
                now = time.time()
                current = int(now) // 60 * 60
                if current > minute:
                    window = windows.pop(minute, Window())
                    if minute != first and current == minute + 60:
                        cloudwatch.put_metric_data(
                            Namespace=cfg.namespace, MetricData=window.data(minute, cfg.lab)
                        )
                        attempts += window.completed + window.failed
                        published.append((minute, window))
                        print(json.dumps({"period": minute, **vars(window)}))
                    minute = current
                if minute != first and now >= minute + 30 and windows[minute].probe is None:
                    started = time.monotonic()
                    success = checkout(probe, cfg.url)
                    if time.time() < minute + 60:
                        windows[minute].probe = success
                        windows[minute].probe_ms = (time.monotonic() - started) * 1000
                        try:
                            response = probe.get(cfg.url + "/dependencies", timeout=4, allow_redirects=False)
                            if response.status_code == 200 and time.time() < minute + 60:
                                windows[minute].dependencies = response.json()
                        except requests.RequestException:
                            pass
                gevent.sleep(0.25)
        if not attempts or (os.environ.get("REQUIRE_HEALTHY") == "true"
                            and not baseline_healthy(first, minute, published)):
            raise RuntimeError("missing traffic or failed baseline")
    finally:
        runner.quit()


if __name__ == "__main__":
    main()
