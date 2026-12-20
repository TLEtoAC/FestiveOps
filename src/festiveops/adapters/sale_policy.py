"""Phase 6 | Preview checkout capacity policy with recorded measurements, never dispatch."""

import argparse
from datetime import UTC, datetime, timedelta
import json
from math import isfinite
from pathlib import Path

from festiveops.core.contracts import Objective, Observation, Proposal
from festiveops.core.policy import evaluate
from .sale_report import assessment


def preview(data, minute, desired=2):
    """Return a counterfactual decision with a fixed target and no execution authority.

    Use the snapshot only as a replay assumption, never as fresh deployment evidence.
    A live change would require new health, capacity and generation checks.
    """
    snapshot = data["capacity"]
    series = data["series"]
    at = datetime.strptime(data["dateUTC"] + " " + minute, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
    values = {k: {minute: v[minute]} for k, v in series.items() if minute in v}
    blocked = dict(mode="dry-run", executed=False, decision="hold")
    if not values.get("attempted") or assessment(values)[0] != "Checkout saturation":
        return blocked | dict(reason="no validated saturation evidence")
    status = snapshot["serviceStatus"]
    running, count, _, _, updated = status["Checkout"]
    if (snapshot["target"] != ["healthy"] or running != count or count < 1
            or any(status[k][2:4] != ["COMPLETED", 1] for k in ("Checkout", "Primary", "Standby"))
            or any(status[k][:2] != [1, 1] for k in ("Primary", "Standby"))):
        return blocked | dict(reason="unstable capacity or dependency")
    previous = datetime.fromisoformat(updated)
    if previous.utcoffset() is None or at - previous < timedelta(seconds=60):
        return blocked | dict(reason="cooldown or unknown generation")
    for key in ("checkout", "primary", "standby"):
        usage = snapshot["maxByMinute"][key].get(minute)
        if type(usage) not in (int, float) or not isfinite(usage) or not 0 <= usage <= 75:
            return blocked | dict(reason="insufficient headroom evidence")
    if not series["probesuccess"][minute] or series["failed"][minute] / series["attempted"][minute] > .01:
        return blocked | dict(reason="investigate availability first")
    obj = Objective(target="checkout", action="set_replicas", read="cpu", unit="basis_points",
                    below=7501, max_capacity=3, windows=3, window_seconds=60,
                    deadline_seconds=900, max_reads=20, max_turns=12, max_changes=2)
    sample = Observation(id="cpu."+at.strftime("%Y%m%d.%H%M"), at=int(at.timestamp()),
                         value=round(series["cpu"][minute]*100), capacity=count,
                         generation=int(previous.timestamp()), unit=obj.unit)
    proposal = Proposal(target=obj.target, action=obj.action, desired=desired, generation=sample.generation,
                        evidence_ids=(sample.id,), reason="saturation")
    rule = evaluate(obj, proposal, (sample,), sample.at)
    if rule != "allow_increment":
        return blocked | dict(reason=rule)
    return dict(mode="dry-run", executed=False, decision="operator review", rule=rule, target=obj.target,
                before=count, proposed=desired, evidence=sample.id,
                limitation="Recorded snapshot only. Recheck live state and quota before any change.")


def main():
    """Print a policy preview without credentials or an AWS client."""
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("minute")
    parser.add_argument("--desired", type=int, default=2)
    args = parser.parse_args()
    try:
        print(json.dumps(preview(json.loads(args.file.read_text()), args.minute, args.desired), indent=2))
    except (KeyError, ValueError, TypeError, IndexError, OSError, AttributeError):
        raise SystemExit("Incomplete or invalid evidence. No action taken.") from None


if __name__ == "__main__":
    main()
