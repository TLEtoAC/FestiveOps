"""Evaluation | Phase 2 replay gate and hostile decisions against the real runner."""

import json
import subprocess
import sys
from dataclasses import replace
from unittest.mock import Mock

import pytest

from festiveops.bootstrap import MANIFEST, build, replay
from festiveops.core.contracts import Proposal, ReadRequest
from festiveops.core.runner import MemoryStore
from festiveops.core.verification import streak


def test_replay_without_cloud_imports():
    """Run in a fresh interpreter and require a fully serializable, cloud-free replay."""
    code = """
import json,sys
from festiveops.bootstrap import replay
print(json.dumps(replay('parcel-backlog')))
assert not {'boto3','botocore','strands','aws_cdk','openai'} & set(sys.modules)
"""
    report = json.loads(subprocess.check_output([sys.executable, "-c", code]))
    assert report == replay("parcel-backlog")
    assert (report["status"], report["changes"], report["passes"]) == ("RESOLVED", 1, 2)
    assert report["elapsed_seconds"] == 180 and report["mode"] == "replay"
    assert [e["observation"]["value"] for e in report["timeline"] if e["observation"]] == [120, 60, 0, 0]


def test_frozen():
    """A successful actuator response alone cannot close a frozen incident."""
    report = replay("parcel-frozen")
    assert report["status"] == "ESCALATED" and report["elapsed_seconds"] == 900
    assert report["changes"] == 1 and report["timeline"][-1]["result"] == "deadline"


@pytest.mark.parametrize("change,reason", [
    ({"target": "unrelated"}, "deny_scope"), ({"action": "unknown"}, "deny_scope"),
    ({"generation": 4}, "deny_generation"), ({"desired": 4}, "deny_capacity"),
    ({"evidence_ids": ()}, "deny_evidence"), ({"evidence_ids": ("obs-1", "bad")}, "deny_evidence")])
def test_denial(change, reason):
    """Reject invalid proposals before any effect and leave terminal states inert."""
    runner = build("parcel-backlog")
    sample = runner.advance().observations[0]
    proposal = Proposal(target=runner.objective.target, action=runner.objective.action, desired=2,
                        generation=sample.generation, evidence_ids=(sample.id,), reason="test")
    runner.provider = Mock()
    runner.provider.decide.return_value = proposal.model_copy(update=change)
    runner.actuator = Mock()
    terminal = runner.advance()
    assert terminal.status == "ESCALATED" and runner.advance() == terminal
    assert runner.store.events[-1].result == reason
    runner.actuator.apply.assert_not_called()


def test_version_and_restart():
    """Reject a stale commit and prevent a thirteenth call after checkpoint recovery."""
    runner = build("parcel-backlog")
    first = runner.advance()
    with pytest.raises(ValueError):
        runner.store.commit(0, first, runner.store.events[0])
    runner.store = MemoryStore(replace(first, turns=runner.objective.max_turns))
    runner.provider = Mock()
    assert runner.advance().status == "ESCALATED"
    runner.provider.decide.assert_not_called()


def test_failed_turn_and_read():
    """Count failed turns and prevent any tool execution outside the manifest."""
    for failure in (True, False):
        runner = build("parcel-backlog")
        runner.provider = Mock()
        if failure:
            runner.provider.decide.side_effect = TimeoutError
        else:
            runner.provider.decide.return_value = ReadRequest(tool="unknown", evidence_ids=())
        state = runner.advance()
        assert state.turns == 1 and state.reads == 0 and state.status == "ESCALATED"


def test_streak():
    """Reject threshold equality, repeat samples and gaps in a recovery streak."""
    runner = build("parcel-backlog")
    obj = runner.objective
    base = runner.advance().observations[0]
    good = base.model_copy(update=dict(id="fresh", at=obj.window_seconds, value=obj.below - 1))
    assert streak(obj, base, good, 0) == 1
    for update in (dict(value=obj.below), dict(at=0), dict(id=base.id), dict(at=121)):
        assert streak(obj, base, good.model_copy(update=update), 1) == 0


@pytest.mark.parametrize("old,new", [('adapter = "parcel"', 'adapter = "os.system"'),
                                     ('unit = "parcels"', 'unit = "seconds"'),
                                     ('windows = 2', 'windows = 0')])
def test_manifest(tmp_path, old, new):
    """Reject unknown factories, mismatched units and invalid window counts on startup."""
    path = tmp_path / "invalid.toml"
    path.write_text(MANIFEST.read_text().replace(old, new, 1))
    with pytest.raises(ValueError):
        build("parcel-backlog", path)


def test_negative_measurement():
    """Fail closed on impossible negative counts even from an unvalidated adapter."""
    runner = build("parcel-frozen")
    runner.advance()
    runner.advance()
    original = runner.observer
    runner.observer = Mock()
    runner.observer.read.side_effect = lambda *args: original.read(*args).model_copy(update={"value": -1})
    assert runner.advance().status == "ESCALATED"
    assert runner.store.events[-1].result == "invalid_observation"
