"""Phase 2 | Durable SQLite checkpoint and timeline store for the core runner."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from festiveops.core.contracts import Observation, Proposal
from festiveops.core.runner import Event, State


def _encode_state(state: State) -> str:
    """Serialize a runner checkpoint to JSON."""
    return json.dumps({
        "deadline": state.deadline,
        "version": state.version,
        "status": state.status,
        "turns": state.turns,
        "reads": state.reads,
        "changes": state.changes,
        "passes": state.passes,
        "observations": [obs.model_dump(mode="json") for obs in state.observations],
    })


def _decode_state(raw: str) -> State:
    """Deserialize a runner checkpoint from JSON."""
    data = json.loads(raw)
    return State(
        deadline=data["deadline"],
        version=data["version"],
        status=data["status"],
        turns=data["turns"],
        reads=data["reads"],
        changes=data["changes"],
        passes=data["passes"],
        observations=tuple(Observation.model_validate(item) for item in data["observations"]),
    )


def _encode_event(event: Event) -> str:
    """Serialize a runner audit event to JSON."""
    return json.dumps({
        "version": event.version,
        "at": event.at,
        "result": event.result,
        "status": event.status,
        "proposal": event.proposal.model_dump(mode="json") if event.proposal else None,
        "observation": event.observation.model_dump(mode="json") if event.observation else None,
    })


def _decode_event(raw: str) -> Event:
    """Deserialize a runner audit event from JSON."""
    data = json.loads(raw)
    return Event(
        version=data["version"],
        at=data["at"],
        result=data["result"],
        status=data["status"],
        proposal=Proposal.model_validate_json(json.dumps(data["proposal"])) if data["proposal"] else None,
        observation=Observation.model_validate_json(json.dumps(data["observation"])) if data["observation"] else None,
    )


class SqliteRunnerStore:
    """Persist runner checkpoints and audit events atomically per incident ID.

    Reopens connections per operation with BEGIN IMMEDIATE so concurrent
    writers or restarted runners enforce optimistic version checks on disk.
    """

    def __init__(self, path: str | Path, incident_id: str, initial: State | None = None):
        """Open or initialize one incident store at a durable filesystem path."""
        self.path = Path(path)
        if str(self.path) == ":memory:":
            raise ValueError("A durable database path is required")
        if not isinstance(incident_id, str) or not incident_id.strip():
            raise ValueError("incident_id is required")
        self.incident_id = incident_id.strip()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._open()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runner_incidents (
                    incident_id TEXT PRIMARY KEY NOT NULL,
                    version INTEGER NOT NULL,
                    state_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runner_events (
                    incident_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    event_json TEXT NOT NULL,
                    PRIMARY KEY (incident_id, version)
                );
            """)
            row = db.execute(
                "SELECT 1 FROM runner_incidents WHERE incident_id=?",
                (self.incident_id,),
            ).fetchone()
            if row is None:
                if initial is None:
                    raise ValueError(f"Unknown incident {self.incident_id} requires an initial state")
                db.execute(
                    "INSERT INTO runner_incidents (incident_id, version, state_json) VALUES (?, ?, ?)",
                    (self.incident_id, initial.version, _encode_state(initial)),
                )

    def _open(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    @property
    def state(self) -> State:
        """Read the latest persisted checkpoint for this incident."""
        with closing(self._open()) as db:
            row = db.execute(
                "SELECT state_json FROM runner_incidents WHERE incident_id=?",
                (self.incident_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"Missing incident {self.incident_id}")
            return _decode_state(row["state_json"])

    @property
    def events(self) -> tuple[Event, ...]:
        """Read the ordered audit timeline for this incident."""
        with closing(self._open()) as db:
            rows = db.execute(
                "SELECT event_json FROM runner_events WHERE incident_id=? ORDER BY version ASC",
                (self.incident_id,),
            ).fetchall()
            return tuple(_decode_event(row["event_json"]) for row in rows)

    def commit(self, expected: int, state: State, event: Event) -> State:
        """Atomically advance the incident version and append one audit event."""
        if state.version != expected + 1 or event.version != state.version:
            raise ValueError("stale checkpoint")
        with closing(self._open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            updated = db.execute(
                "UPDATE runner_incidents SET version=?, state_json=? WHERE incident_id=? AND version=?",
                (state.version, _encode_state(state), self.incident_id, expected),
            ).rowcount
            if updated != 1:
                raise ValueError("stale checkpoint")
            db.execute(
                "INSERT INTO runner_events (incident_id, version, event_json) VALUES (?, ?, ?)",
                (self.incident_id, event.version, _encode_event(event)),
            )
            return state
