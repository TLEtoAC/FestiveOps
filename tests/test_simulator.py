"""Simulator | Verify replay isolation, parcel arithmetic and stale-change rejection."""

import tomllib
from pathlib import Path

import pytest

from festiveops.adapters.simulator import Clock, Parcel, Replay
from festiveops.core.contracts import DecisionContext, Objective, Proposal, ReadRequest


@pytest.fixture
def config():
    """Read the repository manifest once per test and validate its objective."""
    source = Path(__file__).resolve().parents[1] / "environments/parcel-sim/manifest.toml"
    data = tomllib.loads(source.read_text())
    return Objective.model_validate(data["objective"]), data["simulation"]


@pytest.mark.parametrize("frozen, expected", [(True, [120] * 3), (False, [60, 0, 0])])
def test_replay(config, frozen, expected):
    """Exercise a read and change, then compare three minute samples without sleeping."""
    obj, settings = config
    queue = Parcel(settings, frozen)
    replay = Replay(obj)
    clock = Clock()
    allowed = frozenset({obj.read, obj.action})
    read = replay.decide(DecisionContext(evidence_ids=()), allowed, obj.deadline_seconds)
    assert replay.mode == "replay" and isinstance(read, ReadRequest)
    initial = queue.read(read.tool, clock.now, "obs-1")
    assert initial.value == 120
    context = DecisionContext(evidence_ids=(initial.id,), observations=(initial,))
    proposal = replay.decide(context, allowed, obj.deadline_seconds)
    assert isinstance(proposal, Proposal)
    queue.apply(proposal)
    with pytest.raises(ValueError):
        queue.apply(proposal)
    for index, backlog in enumerate(expected, 2):
        clock.advance(obj.window_seconds)
        sample = queue.read(obj.read, clock.now, f"obs-{index}")
        assert sample.value == backlog
        assert sample.capacity == 2 and sample.generation == 1
        assert queue.read(obj.read, clock.now, sample.id) == sample


def test_invalid_inputs_are_atomic(config):
    """Check bad time, scope and absolute count requests leave the same snapshot."""
    obj, settings = config
    queue = Parcel(settings, False)
    clock = Clock()
    with pytest.raises(ValueError):
        clock.advance(-1)
    assert clock.now == 0
    initial = queue.read(obj.read, 10, "obs-1")
    with pytest.raises(ValueError):
        queue.read(obj.read, 9, "old")
    with pytest.raises(ValueError):
        queue.read("unsupported", 11, "bad")
    context = DecisionContext(evidence_ids=(initial.id,), observations=(initial,))
    replay = Replay(obj)
    with pytest.raises(TimeoutError):
        replay.decide(context, frozenset({obj.action}), 10)
    with pytest.raises(ValueError):
        replay.decide(context, frozenset(), 11)
    proposal = replay.decide(context, frozenset({obj.action}), 11)
    for field, value in (
        ("target", "unknown"), ("action", "other"), ("desired", 3),
        ("generation", 2), ("evidence_ids", ("unknown",)),
    ):
        with pytest.raises(ValueError):
            queue.apply(proposal.model_copy(update={field: value}))
    assert queue.read(obj.read, 10, initial.id) == initial
