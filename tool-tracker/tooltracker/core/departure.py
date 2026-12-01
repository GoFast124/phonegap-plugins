"""Warns the crew when the truck is about to leave with tools out, and raises
incidents when it leaves anyway.

- Tools already out when the ignition goes on: warn at once (spec).
- A tool that goes out after the ignition is on (last-minute removal, or
  while idling): warn as soon as the truck starts moving, so idling at a site
  stays quiet.
- The truck has left once it is more than `leave_distance_m` from where the
  ignition went on: raise one incident per missing tool.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from tooltracker.core.config import Config
from tooltracker.core.engine import TruckEngine
from tooltracker.core.geo import distance_m
from tooltracker.core.models import Event, EventKind, Position

NO_FIX_MOVING_S = 60
MOVING_DISTANCE_M = 25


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
        self._start_pos: Position | None = None     # where the ignition went on / truck set off
        self._reset()

    def _reset(self) -> None:
        self._departing = False
        self._warn_now = False
        self._moving_since: datetime | None = None
        self._last_sound: datetime | None = None
        self._acked = False

    def _fast(self, position: Position | None) -> bool:
        return (position is not None and position.speed_kmh is not None
                and position.speed_kmh >= self.config.speed_kmh)

    def _moving(self, position: Position | None) -> bool:
        if position is None:
            return True          # cannot tell: warn rather than stay silent
        if self._fast(position):
            return True
        return (self._start_pos is not None
                and distance_m(self._start_pos, position) > MOVING_DISTANCE_M)

    def update(self, now: datetime, position: Position | None, ignition: bool | None,
               acked: bool) -> DepartureStatus:
        if ignition is not None:
            edge = ignition and not self._prev_ignition
            self._prev_ignition = ignition
            if not ignition:
                self._reset()
                self._start_pos = None
                return DepartureStatus()
            if edge:
                self._start_pos = position
                self._reset()
        else:
            edge = not self._departing and self._fast(position)
            if edge:
                self._start_pos = position
            elif not self._departing and not self._fast(position):
                return DepartureStatus()
        if self._start_pos is None and position is not None and not edge:
            self._start_pos = position

        missing = sorted(self.engine.out_tags())
        if not missing:
            self._reset()
            return DepartureStatus()
        if not self._departing:
            self._departing = True
            self._warn_now = edge
        if acked:
            self._acked = True

        if self._has_left(now, position, ignition):
            incidents = [self._incident(tag, now, position) for tag in missing]
            self.engine.mark_lost(set(missing))
            self._reset()
            return DepartureStatus(incidents=incidents)

        if not self._warn_now and self._moving(position):
            self._warn_now = True
        sound = False
        if self._warn_now and not self._acked and (
                self._last_sound is None or
                (now - self._last_sound).total_seconds() >= self.config.alert_repeat_s):
            sound = True
            self._last_sound = now
        return DepartureStatus(sound=sound, missing=missing)

    def _has_left(self, now: datetime, position: Position | None, ignition: bool | None) -> bool:
        if self._start_pos is not None and position is not None:
            return distance_m(self._start_pos, position) > self.config.leave_distance_m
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
