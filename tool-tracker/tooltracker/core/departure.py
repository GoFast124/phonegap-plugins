"""Warns the crew when the truck is about to leave with tools out, and raises
incidents when it leaves anyway."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from tooltracker.core.config import Config
from tooltracker.core.engine import TruckEngine
from tooltracker.core.geo import distance_m
from tooltracker.core.models import Event, EventKind, Position

NO_FIX_MOVING_S = 60


@dataclass
class DepartureStatus:
    sound: bool = False
    missing: list[str] = field(default_factory=list)
    incidents: list[Event] = field(default_factory=list)


class DepartureMonitor:
    def __init__(self, engine: TruckEngine, config: Config):
        self.engine = engine
        self.config = config
        self._prev_ignition = False
        self._reset()

    def _reset(self) -> None:
        self._departing = False
        self._trigger_pos: Position | None = None
        self._moving_since: datetime | None = None
        self._last_sound: datetime | None = None
        self._acked = False

    def _fast(self, position: Position | None) -> bool:
        return (position is not None and position.speed_kmh is not None
                and position.speed_kmh >= self.config.speed_kmh)

    def update(self, now: datetime, position: Position | None, ignition: bool | None,
               acked: bool) -> DepartureStatus:
        if ignition is not None:
            triggered = ignition and not self._prev_ignition
            self._prev_ignition = ignition
            if not ignition and self._departing:
                self._reset()
        else:
            triggered = not self._departing and self._fast(position)

        missing = sorted(self.engine.out_tags())
        if triggered and missing:
            self._departing = True
            self._trigger_pos = position

        if not self._departing:
            return DepartureStatus()
        if not missing:
            self._reset()
            return DepartureStatus()

        if acked:
            self._acked = True
        if self._has_left(now, position, ignition):
            incidents = [self._incident(tag, now, position) for tag in missing]
            self.engine.mark_lost(set(missing))
            self._reset()
            return DepartureStatus(incidents=incidents)

        sound = False
        if not self._acked and (self._last_sound is None or
                                (now - self._last_sound).total_seconds() >= self.config.alert_repeat_s):
            sound = True
            self._last_sound = now
        return DepartureStatus(sound=sound, missing=missing)

    def _has_left(self, now: datetime, position: Position | None, ignition: bool | None) -> bool:
        if self._trigger_pos is not None and position is not None:
            return distance_m(self._trigger_pos, position) > self.config.leave_distance_m
        # No way to measure distance: treat sustained movement as leaving.
        moving = self._fast(position) or (position is None and bool(ignition))
        if not moving:
            self._moving_since = None
            return False
        if self._moving_since is None:
            self._moving_since = now
        return (now - self._moving_since).total_seconds() >= NO_FIX_MOVING_S

    def _incident(self, tag: str, now: datetime, position: Position | None) -> Event:
        removed = self.engine.removal_of(tag)
        removed_at, removed_pos = removed if removed else (now, None)
        return Event(uuid.uuid4().hex, self.engine.truck_id, EventKind.INCIDENT, tag,
                     removed_at, removed_pos, departed_at=now, departed_position=position)
