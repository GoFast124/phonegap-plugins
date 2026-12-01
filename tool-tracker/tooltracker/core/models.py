"""Shared data types used by the Pi units and the server."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class EventKind(str, Enum):
    ENTERED = "entered"
    REMOVED = "removed"
    UNLOADED = "unloaded"
    INCIDENT = "incident"
    DOOR_IN = "door_in"
    DOOR_OUT = "door_out"
    ROOM_SEEN = "room_seen"


@dataclass(frozen=True)
class Position:
    lat: float
    lon: float
    fix_at: datetime
    speed_kmh: float | None = None

    def to_json(self) -> dict:
        return {"lat": self.lat, "lon": self.lon, "fix_at": self.fix_at.isoformat(),
                "speed_kmh": self.speed_kmh}

    @staticmethod
    def from_json(d: dict | None) -> Position | None:
        if d is None:
            return None
        return Position(d["lat"], d["lon"], datetime.fromisoformat(d["fix_at"]), d.get("speed_kmh"))


@dataclass(frozen=True)
class Sighting:
    tag_id: str
    antenna: str
    seen_at: datetime
    rssi: float | None = None


def _dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


@dataclass(frozen=True)
class Event:
    event_id: str
    unit_id: str
    kind: EventKind
    tag_id: str
    at: datetime
    position: Position | None = None
    departed_at: datetime | None = None
    departed_position: Position | None = None
    clock_synced: bool = True

    def to_json(self) -> dict:
        return {
            "event_id": self.event_id, "unit_id": self.unit_id, "kind": self.kind.value,
            "tag_id": self.tag_id, "at": self.at.isoformat(),
            "position": self.position.to_json() if self.position else None,
            "departed_at": self.departed_at.isoformat() if self.departed_at else None,
            "departed_position": self.departed_position.to_json() if self.departed_position else None,
            "clock_synced": self.clock_synced,
        }

    @staticmethod
    def from_json(d: dict) -> Event:
        return Event(
            event_id=d["event_id"], unit_id=d["unit_id"], kind=EventKind(d["kind"]),
            tag_id=d["tag_id"], at=datetime.fromisoformat(d["at"]),
            position=Position.from_json(d.get("position")),
            departed_at=_dt(d.get("departed_at")),
            departed_position=Position.from_json(d.get("departed_position")),
            clock_synced=d.get("clock_synced", True),
        )
