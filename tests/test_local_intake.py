"""Phase 4 | Exercise real SQLite concurrency, retry and read-only job completion."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from festiveops.adapters.local_intake import LocalIntake

_START = datetime(2026, 12, 20, tzinfo=UTC)
_ARN = "arn:aws:cloudwatch:ap-south-1:123456789012:alarm:demo"


def _event(delivery, minutes=0, state="ALARM", arn=_ARN):
    return SimpleNamespace(delivery_id=str(delivery), timestamp=_START + timedelta(minutes=minutes),
                           state=state, service="checkout", alarm_arn=arn)


def test_concurrent_restart(tmp_path):
    """Redelivery after a commit before queue acknowledgement creates no second job."""
    path = tmp_path / "intake.sqlite"
    store = LocalIntake(path)
    with ThreadPoolExecutor(max_workers=20) as pool:
        outcomes = list(pool.map(store.ingest, [_event(n % 50) for n in range(100)]))
    assert outcomes.count("accepted") == 1 and outcomes.count("duplicate") == 99
    restarted = LocalIntake(path)
    job, = restarted.pending()
    assert job["alarm_arn"] == _ARN
    assert restarted.ingest(_event(10)) == "duplicate"
    with ThreadPoolExecutor(max_workers=8) as pool:
        writes = list(pool.map(lambda n: store.complete(job["id"], {"value": n}), range(20)))
    assert sum(writes) == 1
    assert not restarted.pending()
    row, = restarted.timeline()
    assert row["kind"] == "investigate" and row["report"]["value"] == writes.index(True)
    assert not restarted.complete(job["id"], {})
    assert LocalIntake(path).timeline() == [row]


def test_state_order_and_redaction(tmp_path):
    """Reject old transitions per alarm and never use missing evidence as recovery."""
    store = LocalIntake(tmp_path / "intake.sqlite")
    assert store.ingest(_event("first")) == "accepted"
    assert store.ingest(_event("first", 3)) == "duplicate"
    assert store.ingest(_event("second", 2, "INSUFFICIENT_DATA")) == "accepted"
    assert store.ingest(_event("old", 1, "OK")) == "stale"
    same = _event("same")
    same.timestamp = same.timestamp.astimezone(timezone(timedelta(hours=5, minutes=30)))
    assert store.ingest(same) == "duplicate"
    assert store.ingest(_event("other", 1, arn=_ARN+"2")) == "accepted"
    assert store.ingest(_event("clear", 3, "OK")) == "accepted"
    assert store.ingest(_event("again", 4)) == "accepted"
    assert [r["state"] for r in store.pending()] == ["ALARM", "ALARM", "OK", "ALARM"]
    rows = store.timeline()
    assert [r["kind"] for r in rows] == ["investigate", "investigate", "observe", "verify", "investigate"]
    assert not store.complete(rows[2]["id"], {})
    assert store.complete(rows[0]["id"], {"detail": [_ARN, 123456789012]})
    exported = json.dumps(store.timeline())
    assert "arn:aws" not in exported and "123456789012" not in exported and "first" not in exported


def test_reject_invalid_inputs(tmp_path):
    """Keep malformed transitions and non-JSON results out of durable state."""
    store = LocalIntake(tmp_path / "intake.sqlite")
    event = _event("bad")
    event.timestamp = event.timestamp.replace(tzinfo=None)
    with pytest.raises(ValueError):
        store.ingest(event)
    with pytest.raises(ValueError):
        store.ingest(_event("bad", state="UNKNOWN"))
    assert store.ingest(_event("bad")) == "accepted"
    with pytest.raises(ValueError):
        store.complete(store.pending()[0]["id"], {"value": float("nan")})
    assert len(store.pending()) == 1
