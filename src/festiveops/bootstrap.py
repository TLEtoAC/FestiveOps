"""Integrator | Select trusted offline adapters and emit a redacted replay timeline."""

import argparse
import json
import tomllib
from pydantic import TypeAdapter
from pathlib import Path

from .adapters.simulator import Clock, Parcel, Replay
from .core.contracts import Objective
from .core.runner import Event, MemoryStore, Runner, State

CASES = {"parcel-backlog": False, "parcel-frozen": True}
REGISTRY = {"parcel": (Parcel, Replay, Clock)}
MANIFEST = Path("environments/parcel-sim/manifest.toml")


def build(case: str, path: Path = MANIFEST) -> Runner:
    """Read trusted TOML and construct a fresh replay or reject invalid scope."""
    config = tomllib.loads(path.read_text())
    if set(config) != {"adapter", "simulation", "objective"} or case not in CASES:
        raise ValueError("invalid replay configuration")
    if config["adapter"] not in REGISTRY:
        raise ValueError("unknown adapter")
    simulator, provider, clock = REGISTRY[config["adapter"]]
    obj = Objective.model_validate(config["objective"])
    settings = config["simulation"]
    for name in ("read", "action", "target", "unit", "max_capacity"):
        if settings.get(name) != getattr(obj, name):
            raise ValueError("inconsistent capability")
    if obj.read == obj.action or obj.windows * obj.window_seconds > obj.deadline_seconds:
        raise ValueError("invalid capabilities or time budget")
    adapter = simulator(settings, frozen=CASES[case])
    return Runner(obj, clock(), adapter, adapter, provider(obj), MemoryStore(State(obj.deadline_seconds)))


def replay(case: str) -> dict:
    """Run the bounded virtual incident and return an explicitly labeled report."""
    runner = build(case)
    while runner.store.state.status in ("DECIDE", "VERIFY"):
        runner.advance()
    state = runner.store.state
    return dict(mode="replay", provider="scripted", case=case, status=state.status,
                turns=state.turns, reads=state.reads, changes=state.changes,
                elapsed_seconds=runner.clock.now, passes=state.passes,
                timeline=TypeAdapter(tuple[Event, ...]).dump_python(runner.store.events, mode="json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("case", choices=CASES)
    print(json.dumps(replay(parser.parse_args().case), indent=2))
