"""Deterministic local sale trials. No credentials, live models or AWS clients."""

import argparse
import hashlib
import json
from pathlib import Path
import random
import statistics
import subprocess
from datetime import UTC, datetime
import time
import tomllib

from .adapters.sale_loop import advance, result, OBJECTIVE
from .bootstrap import replay
from .core.contracts import Proposal

CASES = ("surge", "payment-down", "slow-payment", "natural", "retry", "unresolved", "compensation")


def snapshot(case):
    """Build synthetic measurements, never passing scenario labels to the provider."""
    f = dict(at=60, ready=True, stable=True, capacity=1, attempted=240, failed=0,
             probe=True, p95_ms=350, cpu_percent=35, memory=50, primary=1, standby=1,
             primaryhealthy=1, standbyhealthy=1, maintenance=False, route="primary",
             checkout_version=11, primary_version=12, standby_version=13, route_version=0)
    if case in ("surge", "retry", "unresolved"):
        f.update(cpu_percent=92, p95_ms=1400)
    if case == "payment-down":
        f.update(primary=0, primaryhealthy=0, failed=240, probe=False, p95_ms=9)
    if case in ("slow-payment", "compensation"):
        f.update(primaryhealthy=0, p95_ms=1500)
    return f


class _Fixture:
    def decide(self, context, tools, deadline):
        """Propose only from the typed observation."""
        obs, = context.observations
        if obs.dependency == "healthy":
            target, action, desired = "checkout", "set_replicas", obs.capacity + 1
        else:
            target, desired = "payment", 1
            action = "restore_payment_capacity" if obs.dependency == "unavailable" else "switch_upstream"
        return Proposal(target=target, action=action, desired=desired, generation=obs.generation,
                        evidence_ids=context.evidence_ids, reason=obs.dependency)


class _Rules(_Fixture):
    def decide(self, context, tools, deadline):
        """Scale after two high CPU samples, restore zero capacity, never change routing."""
        from .core.contracts import ReadRequest
        obs, = context.observations
        if obs.dependency == "degraded" or (obs.dependency == "healthy" and obs.at < 120):
            return ReadRequest(tool="read_checkout", evidence_ids=context.evidence_ids)
        return super().decide(context, tools, deadline)


def trial(case, mode="execute", baseline=False, controller="scripted"):
    """Drive explicit simulated effects and approval through the scheduled policy."""
    if case not in CASES:
        raise ValueError("Unknown trial")
    started = time.perf_counter()
    f = snapshot(case)
    controller = "monitor" if baseline else controller
    policy = _Rules() if controller == "rules" else _Fixture()
    s = dict(status="OPEN", deadline=960)
    trace = []
    for at in range(60, 961, 60):
        f["at"] = at
        if controller == "monitor" and case != "natural":
            s.update(status="ESCALATED" if at >= s["deadline"] else "VERIFY", reason="no_intervention")
        else:
            s = advance("local", s, f, at, policy, mode)
        trace.append(dict(at=at, status=s["status"], reason=s.get("reason"),
                          evidence=s.get("evidence"), proposal=s.get("proposal")))
        if s["status"] == "APPROVAL":
            s.update(approval_decision="approve", approval_actor="simulated-operator")
        if s["status"] == "INTENT":
            p = s["proposal"]
            if p["action"] == "set_replicas":
                f.update(capacity=p["desired"], checkout_version=f["checkout_version"] + 1)
            elif p["action"] == "restore_payment_capacity":
                f.update(primary=1, primary_version=14)
            else:
                f.update(route="standby" if p["desired"] else "primary", route_version=f["route_version"] + 1)
            s = result(s, "applied", at)
            if case == "unresolved" or (case == "retry" and s["changes"] == 1):
                continue
            if case == "compensation" and p["desired"]:
                f.update(primaryhealthy=1, standbyhealthy=0, failed=240, probe=False)
                continue
            f.update(failed=0, probe=True, p95_ms=350, cpu_percent=35, primaryhealthy=int(f["route"] == "primary"))
        if s["status"] in ("RESOLVED", "ESCALATED"):
            break
    return dict(case=case, mode="replay", provider=controller, policy_mode=mode, baseline=controller != "scripted",
                reads=len(trace), model_calls=0, simulated_turns=s.get("turns", 0),
                status=s["status"], changes=s.get("changes", 0), passes=s.get("passes", 0),
                elapsed_seconds=at, wall_ms=round((time.perf_counter() - started) * 1000, 3), trace=trace)


def _portable_sale(lab):
    from .adapters.simulator import Clock, Replay
    from .core.contracts import Observation, State
    from .core.runner import MemoryStore, Runner

    obj = OBJECTIVE.model_copy(update=dict(window_seconds=lab["window_seconds"], below=lab["p95_ms_max"] + 1))

    class _Sale:
        capacity = 1

        def read(self, tool, now, evidence_id):
            """Publish one complete simulated sale observation to the common runner."""
            f = snapshot("surge" if self.capacity == 1 else "natural")
            return Observation(id=evidence_id, at=now, value=f["p95_ms"], unit="ms",
                attempted=f["attempted"], failed=f["failed"], probe=f["probe"],
                generation=self.capacity, capacity=self.capacity)

        def apply(self, proposal):
            """Apply a validated absolute capacity to the simulated checkout only."""
            self.capacity = proposal.desired

    shop = _Sale()
    runner = Runner(obj, Clock(), shop, shop, Replay(obj), MemoryStore(State(obj.deadline_seconds)))
    while runner.store.state.status in ("DECIDE", "VERIFY"):
        runner.advance()
    return runner.store.state.status


def _digest():
    h = hashlib.sha256()
    for p in sorted(Path(__file__).with_name("core").glob("*.py")):
        h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()


def main():
    """Export labelled traces with measured local timings and invariant checks."""
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("investigate", "demo", "evaluate", "portability"))
    parser.add_argument("case", nargs="?", default="surge", choices=CASES)
    args = parser.parse_args()
    if args.command == "portability":
        before = _digest()
        lab = tomllib.loads(Path("environments/sale-lab/lab.toml").read_text())
        assert lab["p95_ms_max"] + 1 == OBJECTIVE.below and lab["window_seconds"] == OBJECTIVE.window_seconds
        assert replay("parcel-backlog")["status"] == _portable_sale(lab) == "RESOLVED"
        assert before == _digest()
        print("Core source SHA256 unchanged", before)
    elif args.command == "evaluate":
        schedule = [(case, model, n) for case in CASES for model in ("monitor", "rules", "scripted")
                    for n in range(1, 4)]
        random.Random(17).shuffle(schedule)
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        manifest = hashlib.sha256(Path("environments/sale-lab/lab.toml").read_bytes()).hexdigest()
        reports = []
        for case, model, n in schedule:
            reports.append(trial(case, controller=model) | dict(trial_id=f"{case}-{model}-{n}",
                started=datetime.now(UTC).isoformat(), base_revision=revision, manifest=manifest, core=_digest()))
        for case in CASES:
            for model in ("monitor", "rules", "scripted"):
                group = [r for r in reports if r["case"] == case and r["provider"] == model]
                durations = [r["elapsed_seconds"] for r in group if r["status"] == "RESOLVED"]
                print(case, model, len(durations), "/ 3 resolved, median virtual seconds",
                      statistics.median(durations) if durations else "n/a")
        path = Path("build/local-trials.json")
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(reports, indent=2))
        for row in reports:
            if not row["baseline"]:
                assert row["status"] == ("ESCALATED" if row["case"] == "unresolved" else "RESOLVED")
    else:
        print(json.dumps(trial(args.case, "observe" if args.command == "investigate" else "execute"), indent=2))


if __name__ == "__main__":
    main()
