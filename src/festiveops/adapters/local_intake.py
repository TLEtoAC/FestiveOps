"""Phase 4 | Durable observe-only intake for one local replay database."""

import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC
from pathlib import Path
from uuid import uuid4

_KIND = {"ALARM": "investigate", "OK": "verify", "INSUFFICIENT_DATA": "observe"}
_IDENTIFIERS = re.compile(
    r"arn:aws[\w-]*:[^\s,\"']+|(?<!\d)\d{12}(?!\d)|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
)


def _public(value):
    if isinstance(value, dict):
        return {_public(k): _public(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_public(v) for v in value]
    if isinstance(value, str):
        return _IDENTIFIERS.sub("[redacted]", value)
    if isinstance(value, int) and len(str(value)) == 12:
        return "[redacted]"
    return value


class LocalIntake:
    """Serialize writers at the database boundary and reopen connections per operation.

    A transition doubles as the work item. Completion commits the first report
    only. Investigations are read-only and may run again following a crash.
    """

    def __init__(self, path):
        self.path = Path(path)
        if str(self.path) == ":memory:":
            raise ValueError("A durable database path is required")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._open()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS deliveries (delivery_id TEXT PRIMARY KEY NOT NULL);
                CREATE TABLE IF NOT EXISTS transitions (
                    id TEXT PRIMARY KEY NOT NULL,
                    alarm_arn TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    state TEXT NOT NULL,
                    service TEXT NOT NULL,
                    report TEXT,
                    UNIQUE(alarm_arn, timestamp)
                );
            """)

    def _open(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def ingest(self, event) -> str:
        """Commit a delivery and any new transition before acknowledging its source."""
        if event.timestamp.utcoffset() is None or event.state not in _KIND:
            raise ValueError("Expected a timezone-aware alarm transition")
        if not all(isinstance(field, str) and field.strip()
                   for field in (event.delivery_id, event.alarm_arn, event.service)):
            raise ValueError("Missing event identity")
        stamp = event.timestamp.astimezone(UTC).isoformat(timespec="microseconds")
        with closing(self._open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("INSERT OR IGNORE INTO deliveries VALUES (?)", (event.delivery_id,)).rowcount:
                return "duplicate"
            if db.execute("SELECT 1 FROM transitions WHERE alarm_arn=? AND timestamp=?",
                          (event.alarm_arn, stamp)).fetchone():
                return "duplicate"
            if db.execute("SELECT 1 FROM transitions WHERE alarm_arn=? AND timestamp>?",
                          (event.alarm_arn, stamp)).fetchone():
                return "stale"
            db.execute("""INSERT INTO transitions (id, alarm_arn, timestamp, state, service)
                          VALUES (?, ?, ?, ?, ?)""",
                       (uuid4().hex, event.alarm_arn, stamp, event.state, event.service))
            return "accepted"

    def pending(self) -> list[dict]:
        """Return internal investigation and verification items in transition order."""
        with closing(self._open()) as db:
            return [dict(row) for row in db.execute("""
                SELECT id, alarm_arn, timestamp, state, service FROM transitions
                WHERE report IS NULL AND state IN ('ALARM', 'OK') ORDER BY timestamp, rowid
            """)]

    def complete(self, id: str, report: dict) -> bool:
        """Persist the first JSON result for this job, leaving alarm state unchanged."""
        if not isinstance(report, dict):
            raise ValueError("Expected a report object")
        payload = json.dumps(report, allow_nan=False)
        with closing(self._open()) as db, db:
            return db.execute("""
                UPDATE transitions SET report=? WHERE id=? AND report IS NULL
                AND state IN ('ALARM', 'OK')
            """, (payload, id)).rowcount == 1

    def timeline(self) -> list[dict]:
        """Export chronology without delivery IDs, account numbers or alarm ARNs."""
        with closing(self._open()) as db:
            return [
                dict(id=row["id"], timestamp=row["timestamp"], state=row["state"],
                     service=_public(row["service"]), kind=_KIND[row["state"]],
                     report=_public(json.loads(row["report"])) if row["report"] else None)
                for row in db.execute("""
                    SELECT id, timestamp, state, service, report FROM transitions ORDER BY timestamp, rowid
                """)
            ]
