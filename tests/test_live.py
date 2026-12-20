"""Lab operator | Exercise live dashboard boundaries without calling AWS or Groq."""

from datetime import UTC, datetime, timedelta

import pytest

from infra import live


@pytest.mark.parametrize("action,users", [("lab-down", None), ("unknown", 5), ("surge", 5),
                                           ("surge", 201), ("surge", "100"), ("surge", True)])
def test_reject_invalid_launch(action, users):
    """A browser cannot select arbitrary commands or exceed the sale profile."""
    with pytest.raises(ValueError):
        live.launch(action, users)


def test_busy():
    """Refuse overlapping changes even when calls arrive together."""
    with live.lock, pytest.raises(ValueError):
        live.launch("baseline", None)


def test_diagnose(monkeypatch):
    """Only measured counters reach the provider, and the displayed minute matches its citation."""
    end = datetime.now(UTC).replace(second=0, microsecond=0)
    rows = [dict(utc=(end - timedelta(minutes=n)).isoformat(), attempted=120, completed=120,
                 failed=0, heartbeat=1, probesuccess=1, p95=0.05, cpu=15, other="private")
            for n in range(4, 0, -1)]

    async def _ask(evidence, minute, env):
        assert "other" not in evidence["series"]
        assert evidence["series"]["targetresponsetime"][minute] == 0.05
        return dict(minute_index=2, model="test", diagnosis="healthy")

    monkeypatch.setenv("LLM_MODEL", "qwen/qwen3.8-27b")
    monkeypatch.setenv("LLM_PROVIDER", "compatible")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.groq.com/openai/v1/")
    monkeypatch.delenv("LLM_RESPONSE_MODEL", raising=False)
    monkeypatch.setattr(live, "investigate", _ask)
    assert live.diagnose(rows)["row"] == rows[1]
    with pytest.raises(ValueError):
        live.diagnose(rows[1:])


def test_samples_use_utc_and_skip_incomplete_counters():
    """Local SDK timestamps and missing CloudWatch points must not confuse the model."""
    from datetime import timezone

    end = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)
    local = (end - timedelta(minutes=1)).astimezone(timezone(timedelta(hours=5, minutes=30)))
    out = dict(MetricNamespace="FestiveOps/Sale", AlbDimension="lb", ClusterName="ecs", CheckoutService="shop")

    class CloudWatch:
        """Return the SDK's local timestamps for two minutes."""

        def get_metric_data(self, **request):
            """Drop the earlier heartbeat and confirm deployment boundaries."""
            assert request["StartTime"] == end - timedelta(minutes=2)
            values = dict(attempted=100, failed=0, completed=100, heartbeat=1, probesuccess=1, p95=.2, cpu=33)
            return {"MetricDataResults": [
                dict(Id=k, StatusCode="Complete", Timestamps=[local, local - timedelta(minutes=1)],
                     Values=[v, 0 if k == "heartbeat" else v]) for k, v in values.items()]}

    rows = live.samples(CloudWatch(), out, end - timedelta(minutes=3), end)
    assert [r["utc"] for r in rows] == ["2026-12-20T17:59:00+00:00"]


def test_browser_boundaries(monkeypatch):
    """Only same-origin UI actions reach the lab and arbitrary files stay private."""
    import http.client
    import threading

    calls = []
    monkeypatch.setattr(live, "launch", lambda action, users: calls.append((action, users)))
    monkeypatch.setattr(live, "snapshot", lambda: {"rows": []})
    with live.ThreadingHTTPServer(("127.0.0.1", 0), live.Dashboard) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()

        def _send(method, path, **headers):
            client = http.client.HTTPConnection(*server.server_address, timeout=3)
            try:
                client.request(method, path, body='{"action":"surge","users":140}', headers=headers)
                response = client.getresponse()
                response.read()
                return response.status
            finally:
                client.close()

        try:
            headers = {"Host": live.HOST, "X-Lab": "1"}
            assert _send("GET", "/.env", **headers) == 404
            assert _send("GET", "/../.env", **headers) == 404
            assert _send("GET", "/api/state", Host="foreign.test") == 403
            assert _send("GET", "/api/state", **headers) == 200
            assert _send("POST", "/api/run", **headers, Origin="https://foreign.test") == 403
            assert _send("POST", "/api/run", Host=live.HOST, Origin="http://" + live.HOST) == 403
            assert not calls
            assert _send("POST", "/api/run", **headers, Origin="http://" + live.HOST) == 202
            assert calls == [("surge", 140)]
        finally:
            server.shutdown()
            worker.join()
