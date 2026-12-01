"""GPS source interface, a fake, and a gpsd-backed source."""
from __future__ import annotations

import subprocess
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


def system_clock_synced() -> bool:
    """True once the system clock is synchronised (chrony fed by gpsd, or NTP)."""
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                             capture_output=True, text=True, timeout=2)
        return out.stdout.strip() == "yes"
    except Exception:
        return False


class GpsdSource:
    """Reads the current fix from gpsd (gpsd-py3). Speed is converted to km/h.

    Any bad or partial packet gives None rather than an error, so a GPS problem
    never stops the truck unit. Event times come from the system clock, which
    chrony keeps set from GPS (see deploy/pi/install.sh); `has_time` reports
    whether that clock is synchronised.
    """

    def __init__(self, clock_synced=system_clock_synced):
        import gpsd
        self._gpsd = gpsd
        self._clock_synced = clock_synced
        self._connect()

    def _connect(self) -> None:
        try:
            self._gpsd.connect()
        except Exception:
            pass

    def latest(self) -> Position | None:
        try:
            p = self._gpsd.get_current()
            if p.mode < 2 or not p.time:
                return None
            fix_at = datetime.fromisoformat(p.time.replace("Z", "+00:00"))
            speed = p.hspeed * 3.6 if getattr(p, "hspeed", None) is not None else None
            return Position(float(p.lat), float(p.lon), fix_at, speed)
        except Exception:
            self._connect()
            return None

    def has_time(self) -> bool:
        return self._clock_synced()
