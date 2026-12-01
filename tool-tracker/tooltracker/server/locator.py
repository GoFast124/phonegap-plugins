"""Works out where each tool is, which incidents are still open, and which
tools need a check, from the events the units uploaded."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from tooltracker.core.models import Event, EventKind as K, Position
from tooltracker.server.db import row_to_event

TRUCK_KINDS = {K.ENTERED, K.REMOVED, K.UNLOADED, K.INCIDENT}
WORKSHOP_KIND = {K.UNLOADED: "workshop", K.DOOR_IN: "workshop", K.ROOM_SEEN: "workshop",
                 K.DOOR_OUT: "unknown", K.REMOVED: "unknown", K.INCIDENT: "unknown"}
CHECK_AFTER_S = 30 * 60
CLEARING_KINDS = (K.ENTERED.value, K.DOOR_IN.value, K.DOOR_OUT.value, K.ROOM_SEEN.value)


@dataclass(frozen=True)
class Location:
    kind: str                     # "workshop" | "truck" | "unknown"
    unit_id: str | None
    since: datetime
    position: Position | None


def _events_for(conn: sqlite3.Connection, tag_id: str) -> list[Event]:
    rows = conn.execute("SELECT * FROM events WHERE tag_id = ?", (tag_id,))
    # Order by time; at equal times truck events count as later (truck wins).
    return sorted((row_to_event(r) for r in rows),
                  key=lambda e: (e.at, e.kind in TRUCK_KINDS))


def locate(conn: sqlite3.Connection, tag_id: str) -> Location | None:
    events = _events_for(conn, tag_id)
    if not events:
        return None
    latest = events[-1]
    truck_events = [e for e in events if e.kind in TRUCK_KINDS]
    holder = truck_events[-1] if truck_events and truck_events[-1].kind == K.ENTERED else None
    if latest.kind == K.ENTERED or (holder is not None and latest.kind not in TRUCK_KINDS):
        # A truck reader still has the tool: the truck wins over workshop sightings.
        h = holder or latest
        return Location("truck", h.unit_id, h.at, h.position)
    return Location(WORKSHOP_KIND[latest.kind], None, latest.at, latest.position)


def open_incidents(conn: sqlite3.Connection) -> list[Event]:
    rows = conn.execute(
        f"""SELECT i.* FROM events i WHERE i.kind = ? AND NOT EXISTS (
                SELECT 1 FROM events c WHERE c.tag_id = i.tag_id
                AND c.kind IN ({",".join("?" * len(CLEARING_KINDS))})
                AND c.at > COALESCE(i.departed_at, i.at))
            ORDER BY COALESCE(i.departed_at, i.at) DESC""",
        (K.INCIDENT.value, *CLEARING_KINDS))
    return [inc for inc in map(row_to_event, rows) if not _held_elsewhere(conn, inc)]


def _held_elsewhere(conn: sqlite3.Connection, inc: Event) -> bool:
    """True if another truck took the tool in after it left this truck and
    still has it (trucks report only when a tool enters or leaves)."""
    loc = locate(conn, inc.tag_id)
    return (loc is not None and loc.kind == "truck" and loc.unit_id != inc.unit_id
            and loc.since >= inc.at)


def check_list(conn: sqlite3.Connection, now: datetime) -> list[str]:
    tags = [r[0] for r in conn.execute("SELECT DISTINCT tag_id FROM events WHERE kind = ?",
                                       (K.DOOR_IN.value,))]
    flagged = []
    for tag in sorted(tags):
        latest = _events_for(conn, tag)[-1]
        if latest.kind == K.DOOR_IN and (now - latest.at).total_seconds() > CHECK_AFTER_S:
            flagged.append(tag)
    return flagged
