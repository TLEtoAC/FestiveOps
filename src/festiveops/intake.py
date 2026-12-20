"""Phase 4 | Observe trusted CloudWatch transitions and replay a redacted daily export."""

import argparse
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import re

from .adapters.local_intake import LocalIntake
from .adapters.sale_report import assessment

STATES = {"ALARM", "OK", "INSUFFICIENT_DATA"}
REGION = "ap-south-1"


@dataclass(frozen=True)
class Transition:
    """Allow only trusted identifiers and typed state into the worker."""

    delivery_id: str
    alarm_arn: str
    timestamp: datetime
    state: str
    service: str


def normalize(raw, account, registry):
    """Reject unregistered sources and discard free-form reasons and alarm descriptions."""
    try:
        arn, = raw["resources"]
        detail = raw["detail"]
        state = detail["state"]
        stamp = datetime.fromisoformat(state["timestamp"])
        if (not isinstance(raw["resources"], list) or not re.fullmatch(r"[0-9]{12}", account)
                or raw["account"] != account or raw["region"] != REGION
                or raw["source"] != "aws.cloudwatch"
                or raw["detail-type"] != "CloudWatch Alarm State Change"
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", raw["id"])
                or not re.fullmatch(r"FestiveOps-Sale-[A-Za-z0-9_-]+", detail["alarmName"])
                or arn != f"arn:aws:cloudwatch:{REGION}:{account}:alarm:{detail['alarmName']}"
                or registry.get(arn) != "checkout" or state["value"] not in STATES
                or stamp.utcoffset() is None):
            raise ValueError
        return Transition(raw["id"], arn, stamp.astimezone(UTC), state["value"], registry[arn])
    except (TypeError, ValueError, KeyError, OverflowError) as exc:
        raise ValueError("Invalid or unregistered CloudWatch transition") from exc


def consume_once(queue, url, store, account, registry):
    """Poll once. Never acknowledge invalid events or uncertain commits."""
    response = queue.receive_message(QueueUrl=url, MaxNumberOfMessages=1, WaitTimeSeconds=20)
    if not response.get("Messages"):
        return "idle"
    message, = response["Messages"]
    event = normalize(json.loads(message["Body"]), account, registry)
    outcome = store.ingest(event)
    if outcome not in {"opened", "verify", "observed", "duplicate", "stale", "accepted"}:
        raise RuntimeError("Unconfirmed intake")
    queue.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
    return outcome


def _events(data):
    # Historical exports omit account, physical names and original delivery IDs.
    for name, changes in zip(data["historyOrder"], data["history"], strict=True):
        if name not in {"CPU", "Latency", "Errors"}:
            raise ValueError("Unknown alarm")
        for instant, state in changes:
            stamp = datetime.fromisoformat(data["dateUTC"] + "T" + instant)
            if stamp.tzinfo is not None or state not in STATES:
                raise ValueError("Invalid export")
            key = f"offline/{data['dateUTC']}/{name}"
            yield Transition(key + "/" + instant, key, stamp.replace(tzinfo=UTC), state, "checkout")


def _inspect(job, data, events):
    stamp = datetime.fromisoformat(job["timestamp"])
    minute = stamp.replace(second=0, microsecond=0)
    series = data["series"]
    if job["state"] == "ALARM":
        # Only use complete periods already elapsed at the time of the alarm.
        labels = [(minute - timedelta(minutes=n)).strftime("%H:%M") for n in range(1, 5)
                  if (minute - timedelta(minutes=n)).date() == stamp.date()]
        selected = {k: {t: v[t] for t in labels if t in v} for k, v in series.items()}
        if not selected["attempted"]:
            return {"result": "Missing measurements", "mode": "observe"}
        symptom, advice = assessment(selected)
        return {"result": symptom, "recommendation": advice, "mode": "observe"}
    stop = min((e.timestamp for e in events if e.timestamp > stamp and
                (e.state == "ALARM" or e.alarm_arn == job["alarm_arn"])),
               default=minute + timedelta(minutes=16))
    streak = 0
    for offset in range(1, 16):
        start = minute + timedelta(minutes=offset)
        if start.date() != stamp.date() or start + timedelta(minutes=1) > stop:
            break
        key = start.strftime("%H:%M")
        if key not in series["attempted"]:
            streak = 0
            continue
        sample = {k: {key: v[key]} for k, v in series.items() if key in v}
        healthy = assessment(sample)[0] == "No threshold breach"
        streak = streak + 1 if healthy else 0
        if streak == 3:
            return {"result": "Three fresh healthy minutes", "through": key}
    return {"result": "Insufficient fresh evidence"}


def replay(path, store):
    """Import a complete daily export, resuming any work left by interrupted runs."""
    data = json.loads(Path(path).read_text())
    events = sorted(_events(data), key=lambda e: e.timestamp)
    for event in events:
        store.ingest(event)
    for job in store.pending():
        if job["alarm_arn"] in {event.alarm_arn for event in events}:
            store.complete(job["id"], _inspect(job, data, events))


def main():
    """Run the local timeline or explicitly poll one preconfigured Mumbai queue."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=Path("build/incidents.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("replay").add_argument("files", nargs="+", type=Path)
    commands.add_parser("timeline")
    poll = commands.add_parser("poll")
    poll.add_argument("config", type=Path)
    args = parser.parse_args()
    if args.command == "poll":
        import boto3
        from .adapters.dynamo_intake import DynamoIntake
        cfg = json.loads(args.config.read_text())
        account = cfg["account"]
        url = f"https://sqs.{REGION}.amazonaws.com/{account}/FestiveOps-Intake-Alerts"
        if not re.fullmatch(r"[0-9]{12}", account) or not re.fullmatch(
                r"FestiveOps-Intake-Incidents[A-Za-z0-9-]+", cfg["table"]):
            parser.error("Expected an intake stack configuration")
        session = boto3.Session(region_name=REGION)
        store = DynamoIntake(session.client("dynamodb"), cfg["table"])
        print(consume_once(session.client("sqs"), url, store, account,
                           {arn: "checkout" for arn in cfg["alarms"]}))
        return
    store = LocalIntake(args.db)
    for path in getattr(args, "files", []):
        replay(path, store)
    print(json.dumps(store.timeline(), indent=2))


if __name__ == "__main__":
    main()
