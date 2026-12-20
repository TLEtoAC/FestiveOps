"""Bundle measured CloudWatch trials into a self-contained local HTML viewer."""

import argparse
from datetime import date, datetime, timedelta
import json
import math
from pathlib import Path
from festiveops.adapters.sale_report import assessment

HERE = Path(__file__).resolve().parent
METRICS = ("attempted", "completed", "failed", "probesuccess", "heartbeat", "targetresponsetime", "cpu")
ORIGINAL = [
    ("Slow payment", "17:06", "17:15"), ("Slow payment", "17:25", "17:34"),
    ("Payment outage", "16:13", "16:20"), ("Payment outage", "16:38", "16:45"),
    ("40-user surge", "15:59", "16:07"), ("40-user surge", "16:26", "16:32"),
]


def window(series, start):
    """Collect only adjoining full UTC minutes with complete and consistent counters."""
    t = datetime.strptime(start, "%H:%M")
    rows = []
    while t.day == 1 and (at := t.strftime("%H:%M")) in series["attempted"]:
        values = [series[k][at] for k in METRICS]
        if not all(math.isfinite(x) and x >= 0 for x in values):
            raise ValueError(f"Invalid metric at {at}")
        attempts, completed, failed, probe, heartbeat, seconds, cpu = values
        if completed + failed != attempts or heartbeat != 1 or probe not in (0, 1):
            raise ValueError(f"Inconsistent counters at {at}")
        rows.append(dict(time=at, orders=completed, failures=failed, attempts=attempts,
                         probe=probe, latency=seconds * 1000, cpu=cpu))
        t += timedelta(minutes=1)
    if len(rows) < 3:
        raise ValueError(f"Need three full minutes from {start}")
    return rows


def trials(path, pairs):
    """Keep the ground truth in the offline presentation layer only."""
    data = json.loads(path.read_text())
    day = date.fromisoformat(data["dateUTC"]).isoformat()
    events = sorted((time, name, state) for name, changes in zip(
        data["historyOrder"], data["history"], strict=True) for time, state in changes)
    result = []
    for name, start, reset in pairs:
        before, after = [window(data["series"], at) for at in (start, reset)]
        if before[-1]["time"] >= reset:
            raise ValueError("Trial and recovery must be separate")
        history = [event for event in events if start <= event[0][:5] <= after[-1]["time"]]
        values = {k: {m["time"]: data["series"][k][m["time"]] for m in before} for k in METRICS}
        symptom, advice = assessment(values)
        result.append(dict(name=name, date=day, history=history, before=before, after=after,
                           symptom=symptom, advice=advice))
    return result


def main():
    """Refresh the data island in index.html, leaving all presentation code intact."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extra", type=Path, help="Additional AWS evidence in the original JSON schema")
    parser.add_argument("--pair", nargs=2, action="append", metavar=("SURGE_UTC", "RECOVERY_UTC"),
                        help="First complete minutes HH:MM. Repeat for each additional trial.")
    args = parser.parse_args()
    runs = trials(HERE.parent / "docs/branches/faults-20261219.json", ORIGINAL)
    if bool(args.extra) != bool(args.pair):
        parser.error("--extra and --pair must be used together")
    if not args.extra:
        args.extra = HERE.parent / "docs/branches/faults-20261220.json"
        args.pair = [("03:52", "03:58"), ("04:04", "04:10")]
    if args.extra:
        runs = trials(args.extra, [("200-user surge", *pair) for pair in args.pair]) + runs
    path = HERE / "index.html"
    marker = '<script type="application/json" id="runs">'
    header, rest = path.read_text().split(marker)
    _, tail = rest.split("</script>", 1)
    payload = json.dumps(runs, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    path.write_text(header + marker + payload + "</script>" + tail)
    print(f"Bundled {len(runs)} recorded trials in {path.name}")


if __name__ == "__main__":
    main()
