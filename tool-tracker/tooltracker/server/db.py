"""Server database (SQLite): tools, units (Pi devices), events and settings."""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path

from tooltracker.core.models import Event, EventKind, Position

SCHEMA = """
CREATE TABLE IF NOT EXISTS tools (tag_id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS units (unit_id TEXT PRIMARY KEY, token_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    unit_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    tag_id TEXT NOT NULL,
    at TEXT NOT NULL,
    lat REAL, lon REAL, fix_at TEXT, speed REAL,
    departed_at TEXT,
    dep_lat REAL, dep_lon REAL, dep_fix_at TEXT,
    clock_synced INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS events_tag_at ON events (tag_id, at);
"""


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def add_unit(conn: sqlite3.Connection, unit_id: str) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute("INSERT OR REPLACE INTO units VALUES (?, ?)", (unit_id, _hash(token)))
    return token


def unit_for_token(conn: sqlite3.Connection, token: str) -> str | None:
    row = conn.execute("SELECT unit_id FROM units WHERE token_hash = ?", (_hash(token),)).fetchone()
    return row[0] if row else None


def add_tool(conn: sqlite3.Connection, tag_id: str, name: str) -> None:
    conn.execute("INSERT OR REPLACE INTO tools VALUES (?, ?)", (tag_id, name))


def registry(conn: sqlite3.Connection) -> dict[str, str]:
    return {r["tag_id"]: r["name"] for r in conn.execute("SELECT tag_id, name FROM tools")}


def get_setting(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def insert_events(conn: sqlite3.Connection, events: list[Event]) -> tuple[int, int]:
    accepted = 0
    with conn:
        for e in events:
            p, d = e.position, e.departed_position
            cur = conn.execute(
                "INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (e.event_id, e.unit_id, e.kind.value, e.tag_id, e.at.isoformat(),
                 p.lat if p else None, p.lon if p else None, _iso(p.fix_at) if p else None,
                 p.speed_kmh if p else None, _iso(e.departed_at),
                 d.lat if d else None, d.lon if d else None, _iso(d.fix_at) if d else None,
                 int(e.clock_synced)))
            accepted += cur.rowcount
    return accepted, len(events) - accepted


def row_to_event(r: sqlite3.Row) -> Event:
    pos = Position(r["lat"], r["lon"], datetime.fromisoformat(r["fix_at"]), r["speed"]) \
        if r["lat"] is not None else None
    dep = Position(r["dep_lat"], r["dep_lon"], datetime.fromisoformat(r["dep_fix_at"])) \
        if r["dep_lat"] is not None else None
    return Event(r["event_id"], r["unit_id"], EventKind(r["kind"]), r["tag_id"],
                 datetime.fromisoformat(r["at"]), pos,
                 datetime.fromisoformat(r["departed_at"]) if r["departed_at"] else None,
                 dep, bool(r["clock_synced"]))


def all_events(conn: sqlite3.Connection) -> list[Event]:
    return [row_to_event(r) for r in conn.execute("SELECT * FROM events ORDER BY at, event_id")]
