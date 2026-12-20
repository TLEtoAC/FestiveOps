"""Evaluation | Verify durable runner checkpointing, restart recovery and version locks."""

import pytest

from festiveops.adapters.simulator import Clock
from festiveops.adapters.sqlite_runner_store import SqliteRunnerStore
from festiveops.bootstrap import build, replay
from festiveops.core.runner import Runner, State


def test_runner_survives_restart_mid_incident(tmp_path):
    """Stop mid-incident, reload from SQLite in a fresh Runner and reach RESOLVED."""
    db_path = tmp_path / "runner.sqlite3"
    base = build("parcel-backlog")
    store_one = SqliteRunnerStore(db_path, "INC-PERSIST-1", base.store.state)
    base.store = store_one

    # Run two steps: read obs-1, then propose + apply capacity=2 (enters VERIFY).
    mid = base.advance()
    assert mid.status == "DECIDE" and mid.reads == 1
    mid = base.advance()
    assert mid.status == "VERIFY" and mid.changes == 1 and mid.version == 2

    # Simulate process restart with a fresh Runner and reloaded SqliteRunnerStore.
    reloaded_store = SqliteRunnerStore(db_path, "INC-PERSIST-1")
    assert reloaded_store.state == mid
    assert len(reloaded_store.events) == 2

    resumed = Runner(
        objective=base.objective,
        clock=Clock(now=reloaded_store.events[-1].at),
        observer=base.observer,
        actuator=base.actuator,
        provider=base.provider,
        store=reloaded_store,
    )
    while resumed.store.state.status not in ("RESOLVED", "ESCALATED"):
        resumed.advance()

    expected = replay("parcel-backlog")
    final = resumed.store.state
    assert final.status == expected["status"] == "RESOLVED"
    assert (final.turns, final.reads, final.changes, final.passes) == (
        expected["turns"], expected["reads"], expected["changes"], expected["passes"]
    )
    assert len(resumed.store.events) == len(expected["timeline"])


def test_sqlite_store_rejects_stale_writer_and_bad_init(tmp_path):
    """Enforce optimistic version locking across independent store instances."""
    db_path = tmp_path / "race.sqlite3"
    with pytest.raises(ValueError):
        SqliteRunnerStore(":memory:", "INC-1", State(deadline=100))
    with pytest.raises(ValueError):
        SqliteRunnerStore(db_path, "INC-MISSING")

    base = build("parcel-backlog")
    store_a = SqliteRunnerStore(db_path, "INC-RACE", base.store.state)
    store_b = SqliteRunnerStore(db_path, "INC-RACE")

    base.store = store_a
    next_state = base.advance()
    event = store_a.events[-1]

    with pytest.raises(ValueError, match="stale checkpoint"):
        store_b.commit(0, next_state, event)
    assert store_b.state.version == 1
