"""GPS source interface, a fake, and a gpsd-backed source."""
from __future__ import annotations

from datetime import datetime
from typing import Protocol

from tooltracker.core.models import Position


class GpsSource(Protocol):
    def latest(self) -> Position | None: ...
    def has_time(self) -> bool: ...


class FakeGps:
    def __init__(self, position: Position | None = None, time_ok: bool = False):
        self.position = position
        self.time_ok = time_ok

    def latest(self) -> Position | None:
        return self.position

    def has_time(self) -> bool:
        return self.time_ok


class GpsdSource:
    """Reads the current fix from gpsd (gpsd-py3). Speed is converted to km/h."""

    def __init__(self):
        import gpsd
        self._gpsd = gpsd
        gpsd.connect()
        self._time_ok = False

    def latest(self) -> Position | None:
        try:
            p = self._gpsd.get_current()
        except Exception:
            return None
        if getattr(p, "time", None):
            self._time_ok = True
        if p.mode < 2:
            return None
        fix_at = datetime.fromisoformat(p.time.replace("Z", "+00:00"))
        speed = p.hspeed * 3.6 if getattr(p, "hspeed", None) is not None else None
        return Position(p.lat, p.lon, fix_at, speed)

    def has_time(self) -> bool:
        return self._time_ok
