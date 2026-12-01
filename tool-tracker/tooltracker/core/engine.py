"""Tracks which registered tools are in a truck, removed from it, or lost."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from tooltracker.core.config import Config
from tooltracker.core.geo import in_zone
from tooltracker.core.models import Event, EventKind, Position

Seen = tuple[datetime, Position | None]


def _seen_to_json(v: Seen) -> dict:
    return {"at": v[0].isoformat(), "position": v[1].to_json() if v[1] else None}


def _seen_from_json(d: dict) -> Seen:
    return datetime.fromisoformat(d["at"]), Position.from_json(d["position"])


@dataclass
class EngineState:
    in_truck: dict[str, Seen] = field(default_factory=dict)
    out: dict[str, Seen] = field(default_factory=dict)
    lost: dict[str, Seen] = field(default_factory=dict)
    last_fix: Position | None = None

    def to_json(self) -> dict:
        return {
            "in_truck": {k: _seen_to_json(v) for k, v in self.in_truck.items()},
            "out": {k: _seen_to_json(v) for k, v in self.out.items()},
            "lost": {k: _seen_to_json(v) for k, v in self.lost.items()},
            "last_fix": self.last_fix.to_json() if self.last_fix else None,
        }

    @staticmethod
    def from_json(d: dict) -> EngineState:
        return EngineState(
            in_truck={k: _seen_from_json(v) for k, v in d["in_truck"].items()},
            out={k: _seen_from_json(v) for k, v in d["out"].items()},
            lost={k: _seen_from_json(v) for k, v in d["lost"].items()},
            last_fix=Position.from_json(d["last_fix"]),
        )


class TruckEngine:
    def __init__(self, truck_id: str, config: Config):
        self.truck_id = truck_id
        self.config = config
        self.registry: set[str] = set()
        self.state = EngineState()

    def set_registry(self, tags: set[str]) -> None:
        self.registry = set(tags)

    def _event(self, kind: EventKind, tag: str, at: datetime, pos: Position | None) -> Event:
        return Event(uuid.uuid4().hex, self.truck_id, kind, tag, at, pos)

    def observe(self, tags_seen: set[str], now: datetime, position: Position | None) -> list[Event]:
        st = self.state
        if position is not None:
            st.last_fix = position
        events: list[Event] = []
        for tag in sorted(tags_seen & self.registry):
            if tag not in st.in_truck:
                st.out.pop(tag, None)
                st.lost.pop(tag, None)
                events.append(self._event(EventKind.ENTERED, tag, now, st.last_fix))
            st.in_truck[tag] = (now, st.last_fix)
        for tag, (seen_at, pos) in sorted(st.in_truck.items()):
            if tag in tags_seen or (now - seen_at).total_seconds() <= self.config.grace_s:
                continue
            del st.in_truck[tag]
            c = self.config
            if pos is not None and in_zone(pos, c.workshop_lat, c.workshop_lon, c.workshop_radius_m):
                events.append(self._event(EventKind.UNLOADED, tag, seen_at, pos))
            else:
                st.out[tag] = (seen_at, pos)
                events.append(self._event(EventKind.REMOVED, tag, seen_at, pos))
        return events

    def out_tags(self) -> set[str]:
        return set(self.state.out)

    def removal_of(self, tag_id: str) -> Seen | None:
        return self.state.out.get(tag_id) or self.state.lost.get(tag_id)

    def mark_lost(self, tag_ids: set[str]) -> None:
        for tag in tag_ids:
            if tag in self.state.out:
                self.state.lost[tag] = self.state.out.pop(tag)

    def snapshot(self) -> EngineState:
        return EngineState.from_json(self.state.to_json())

    def restore(self, state: EngineState, now: datetime) -> None:
        self.state = EngineState.from_json(state.to_json())
        self.state.in_truck = {t: (now, p) for t, (_, p) in self.state.in_truck.items()}
