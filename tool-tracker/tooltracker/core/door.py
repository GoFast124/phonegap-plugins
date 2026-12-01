"""Workshop door direction and room sightings.

Door antennas are named `door_outer` and `door_inner`; room antennas start with
`room_`. A tool read by the outer then the inner antenna within the window came
in; inner then outer went out.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from tooltracker.core.config import Config
from tooltracker.core.models import Event, EventKind, Sighting

OUTER, INNER = "door_outer", "door_inner"


class DoorDirectionDetector:
    def __init__(self, unit_id: str, config: Config, window_s: float = 5):
        self.unit_id = unit_id
        self.config = config
        self.window_s = window_s
        self._pass: dict[str, tuple[str, datetime]] = {}    # tag -> (first antenna, time)
        self._quiet_until: dict[str, datetime] = {}

    def observe(self, sightings: list[Sighting], now: datetime) -> list[Event]:
        events = []
        for sg in sorted(sightings, key=lambda x: x.seen_at):
            if sg.antenna not in (OUTER, INNER):
                continue
            tag = sg.tag_id
            quiet = self._quiet_until.get(tag)
            if quiet is not None and now <= quiet:
                continue
            first = self._pass.get(tag)
            if first is None or (now - first[1]).total_seconds() > self.window_s:
                self._pass[tag] = (sg.antenna, now)
                continue
            if sg.antenna == first[0]:
                continue
            kind = EventKind.DOOR_IN if first[0] == OUTER else EventKind.DOOR_OUT
            events.append(Event(uuid.uuid4().hex, self.unit_id, kind, tag, now))
            del self._pass[tag]
            self._quiet_until[tag] = now + timedelta(seconds=self.config.door_debounce_s)
        return events


class RoomScanner:
    """Reports a tool when it appears in the room: on its first read, or after it
    has been unread for `room_interval_s`. A tool sitting on the shelf is not
    reported again and again."""

    def __init__(self, unit_id: str, config: Config):
        self.unit_id = unit_id
        self.config = config
        self._last_read: dict[str, datetime] = {}

    def observe(self, sightings: list[Sighting], now: datetime) -> list[Event]:
        events = []
        for tag in sorted({sg.tag_id for sg in sightings if sg.antenna.startswith("room_")}):
            last = self._last_read.get(tag)
            self._last_read[tag] = now
            if last is not None and (now - last).total_seconds() < self.config.room_interval_s:
                continue
            events.append(Event(uuid.uuid4().hex, self.unit_id, EventKind.ROOM_SEEN, tag, now))
        return events

