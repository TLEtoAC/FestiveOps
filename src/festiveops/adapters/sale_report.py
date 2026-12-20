"""Sale lab | Replay exported one-minute CloudWatch observations without AWS or model access."""

import argparse
import json
from datetime import date, time
from math import isfinite
from pathlib import Path

_CUSTOM = ("attempted", "completed", "failed", "probesuccess", "heartbeat")
_FIELDS = (*_CUSTOM, "targetresponsetime", "cpu")
_GUIDANCE = {
    "Checkout saturation": "Check capacity. If one replica is ready, request approval for two.",
    "Possible payment outage": "Check payment health. If desired count is zero, request restoration to one.",
    "Possible slow dependency": "Inspect payment latency and standby health. Ask an operator to review routing.",
    "Checkout errors": "Inspect checkout logs and payment health before proposing changes.",
    "Insufficient evidence": "Check missing or inconsistent telemetry. Hold changes.",
}


def _classify(values):
    if any(type(v) not in (int, float) or not isfinite(v) or v < 0 for v in values):
        return "Insufficient evidence"
    attempted, completed, failed, probe, heartbeat, latency, cpu = values
    if (not all(float(n).is_integer() for n in values[:3]) or attempted != completed + failed
            or attempted < 100 or heartbeat != 1 or probe not in (0, 1) or cpu > 100):
        return "Insufficient evidence"
    if cpu > 75:
        return "Checkout saturation"
    if failed == attempted and not probe:
        return "Possible payment outage"
    if failed / attempted > 0.01 or not probe:
        return "Checkout errors"
    if latency > 0.8:
        return "Possible slow dependency"
    return "Healthy"


def _minute(label):
    stamp = time.fromisoformat(label)
    if stamp.strftime("%H:%M") != label:
        raise ValueError("Expected UTC minute HH:MM")
    return stamp.hour * 60 + stamp.minute


def _segments(series):
    # ALB and CPU can report during startup or idle periods without any driver traffic.
    minutes = sorted(set().union(*(series.get(k, {}) for k in _CUSTOM)))
    if not minutes:
        raise ValueError("No driver observations")
    previous, state, rows = -2, None, []
    for label in minutes:
        minute = _minute(label)
        values = [series.get(k, {}).get(label) for k in _FIELDS]
        current = _classify(values)
        if rows and (minute != previous + 1 or current != state):
            yield state, rows
            rows = []
        rows.append((label, values))
        previous, state = minute, current
    yield state, rows


def assessment(series):
    """Return the most frequent unhealthy symptom and advice without operator labels."""
    counts = {}
    for state, rows in _segments(series):
        if state == "Insufficient evidence":
            return state, _GUIDANCE[state]
        if state != "Healthy":
            counts[state] = counts.get(state, 0) + len(rows)
    if not counts:
        return "No threshold breach", "Keep capacity unchanged and continue monitoring."
    state = max(counts, key=counts.get)
    return state, _GUIDANCE[state]


def report(evidence):
    """Group adjacent observations by symptom and verify recovery from fresh measurements."""
    day = date.fromisoformat(evidence["dateUTC"])
    lines = [
        f"FestiveOps | {day} UTC | Offline replay",
        "Rule-based hypotheses only. No changes executed.",
        "Recovery requires 3 consecutive complete minutes with >=100 attempts each, "
        "errors <=1%, p95 <=800 ms, CPU <=75% and successful heartbeat and probe.",
    ]
    pending = False
    for state, rows in _segments(evidence["series"]):
        span = f"{rows[0][0]}–{rows[-1][0]}"
        if state == "Insufficient evidence":
            lines.append(f"{span} | {state} | {_GUIDANCE[state]}")
            continue
        attempted, completed, failed, probes, _, latency, cpu = zip(*(v for _, v in rows))
        lines.append(f"{span} | {state} | {sum(completed):,.0f}/{sum(attempted):,.0f} completed "
                     f"| {sum(failed):,.0f} failed | probes {sum(probes):.0f}/{len(rows)} "
                     f"| peak minute p95 {max(latency)*1000:.1f} ms | peak CPU {max(cpu):.1f}%")
        if state != "Healthy":
            pending = True
            lines.append(f"  {_GUIDANCE[state]}")
        elif len(rows) >= 3:
            check = "Recovery verified" if pending else "Health verified"
            lines.append(f"  {check} through the {rows[2][0]} minute.")
            pending = False
    if pending:
        lines.append("Recovery unverified. Escalate for review.")
    lines.append("Gaps split runs. Recovery does not establish cause or prove sustained load.")
    return "\n".join(lines)


def main():
    """Print a read-only incident timeline from a daily sale metrics export."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        print(report(json.loads(args.file.read_text(encoding="utf-8"))))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        parser.error(f"Invalid evidence file ({exc})")


if __name__ == "__main__":
    main()
