"""SQLite WAL event log and canonical JSON-LD export for Butterfly Effect."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


JSONLD_CONTEXT = {
    "@vocab": "https://butterfly-effect.dev/vocab#",
    "schema": "https://schema.org/",
    "prov": "http://www.w3.org/ns/prov#",
    "id": "@id",
    "type": "@type",
    "createdAt": "schema:dateCreated",
    "contentDigest": "prov:value",
}


def canonical_json(data: Any) -> str:
    """Serialize data deterministically with sorted keys and compact separators."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_record_digest(data: Any) -> str:
    """Compute SHA-256 digest of canonical JSON representation."""
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


def to_jsonld(
    payload: dict[str, Any],
    record_type: str = "RippleAnalysisRecord",
    record_id: str | None = None,
) -> dict[str, Any]:
    """Wrap an analysis payload in a canonical JSON-LD envelope with provenance digest."""
    digest = compute_record_digest(payload)
    rid = record_id or f"urn:butterfly-effect:{record_type.lower()}:{digest[:16]}"
    return {
        "@context": JSONLD_CONTEXT,
        "@id": rid,
        "@type": record_type,
        "createdAt": payload.get("generated_at")
        or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "contentDigest": f"sha256:{digest}",
        "payload": payload,
    }


class EventStore:
    """Append-only SQLite WAL event log for scans, impact runs, simulations, and receipts."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_db(self) -> None:
        conn = self._connect()
        try:
            with conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        event_type TEXT NOT NULL,
                        target TEXT NOT NULL,
                        digest TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
                    CREATE INDEX IF NOT EXISTS idx_events_target ON events(target);
                    """
                )
        finally:
            conn.close()

    def record_event(self, event_type: str, target: str, payload: dict[str, Any]) -> int:
        """Append an event to the WAL log and return its row id."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        conn = self._connect()
        try:
            with conn:
                cur = conn.execute(
                    "INSERT INTO events(event_type, target, digest, created_at, payload_json) VALUES (?, ?, ?, ?, ?)",
                    (event_type, target, digest, now, serialized),
                )
                return int(cur.lastrowid or 0)
        finally:
            conn.close()

    def list_events(self, event_type: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """Retrieve recent events from the WAL log."""
        conn = self._connect()
        try:
            with conn:
                if event_type:
                    rows = conn.execute(
                        "SELECT id, event_type, target, digest, created_at, payload_json "
                        "FROM events WHERE event_type = ? ORDER BY id DESC LIMIT ?",
                        (event_type, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT id, event_type, target, digest, created_at, payload_json "
                        "FROM events ORDER BY id DESC LIMIT ?",
                        (limit,),
                    ).fetchall()
        finally:
            conn.close()
        results: list[dict[str, Any]] = []
        for row_id, etype, target, digest, created_at, payload_json in rows:
            results.append(
                {
                    "id": row_id,
                    "event_type": etype,
                    "target": target,
                    "digest": digest,
                    "created_at": created_at,
                    "payload": json.loads(payload_json),
                }
            )
        return results
