"""Local SQLite store on the Pi: an outbox of events, the engine state and the
tag-to-name registry. Every write is committed at once so a power cut loses
nothing."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from tooltracker.core.engine import EngineState
from tooltracker.core.models import Event

SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT UNIQUE NOT NULL,
    body TEXT NOT NULL,
    sent INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS registry (tag_id TEXT PRIMARY KEY, name TEXT NOT NULL);
"""


class Store:
    def __init__(self, path: Path):
        self.conn = sqlite3.connect(str(path), isolation_level=None)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.executescript(SCHEMA)

    def add_events(self, events: list[Event]) -> None:
        with self.conn:
            self.conn.executemany(
                "INSERT OR IGNORE INTO outbox (event_id, body) VALUES (?, ?)",
                [(e.event_id, json.dumps(e.to_json())) for e in events])

    def pending(self, limit: int = 100) -> list[Event]:
        rows = self.conn.execute(
            "SELECT body FROM outbox WHERE sent = 0 ORDER BY seq LIMIT ?", (limit,))
        return [Event.from_json(json.loads(r[0])) for r in rows]

    def mark_sent(self, event_ids: list[str]) -> None:
        with self.conn:
            self.conn.executemany("UPDATE outbox SET sent = 1 WHERE event_id = ?",
                                  [(i,) for i in event_ids])

    def mark_failed(self, event_ids: list[str]) -> None:
        """Set aside events the server refused, so they stop blocking uploads."""
        with self.conn:
            self.conn.executemany("UPDATE outbox SET sent = 2 WHERE event_id = ?",
                                  [(i,) for i in event_ids])

    def failed_count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM outbox WHERE sent = 2").fetchone()[0]

    def prune_sent(self, keep: int = 10000) -> None:
        """Delete uploaded events, keeping only the newest `keep` of them."""
        with self.conn:
            self.conn.execute(
                """DELETE FROM outbox WHERE sent = 1 AND seq NOT IN
                   (SELECT seq FROM outbox WHERE sent = 1 ORDER BY seq DESC LIMIT ?)""", (keep,))

    def save_state(self, state: EngineState) -> None:
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO kv VALUES ('engine_state', ?)",
                              (json.dumps(state.to_json()),))

    def load_state(self) -> EngineState | None:
        row = self.conn.execute("SELECT value FROM kv WHERE key = 'engine_state'").fetchone()
        return EngineState.from_json(json.loads(row[0])) if row else None

    def save_registry(self, tags: dict[str, str]) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM registry")
            self.conn.executemany("INSERT INTO registry VALUES (?, ?)", list(tags.items()))

    def load_registry(self) -> dict[str, str]:
        return dict(self.conn.execute("SELECT tag_id, name FROM registry"))
