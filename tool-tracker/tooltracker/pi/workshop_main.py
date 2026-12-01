"""Main loop of the workshop unit: door movements and room contents."""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from tooltracker.core.config import Config, load_config
from tooltracker.core.door import DoorDirectionDetector, RoomScanner
from tooltracker.pi.reader import RfidReader
from tooltracker.pi.store import Store

log = logging.getLogger(__name__)
ROUND_S = 0.5


def run_workshop(config: Config, reader: RfidReader, store: Store,
                 clock: Callable[[], datetime], sleep: Callable[[float], None],
                 max_rounds: int | None = None,
                 on_round: Callable[[datetime], None] | None = None) -> None:
    door = DoorDirectionDetector(config.unit_id, config)
    room = RoomScanner(config.unit_id, config)
    rounds = 0
    while max_rounds is None or rounds < max_rounds:
        rounds += 1
        now = clock()
        try:
            sightings = reader.read_round()
        except Exception:
            log.exception("reader failed; skipping this round")
            sightings = []
        events = door.observe(sightings, now) + room.observe(sightings, now)
        if events:
            store.add_events(events)
        if on_round is not None:
            on_round(now)
        sleep(ROUND_S)


def main() -> None:  # pragma: no cover - wires real hardware
    from tooltracker.pi.reader import SerialUhfReader
    logging.basicConfig(level=logging.INFO)
    config = load_config(Path(os.environ.get("TOOLTRACKER_CONFIG", "/etc/tooltracker.toml")))
    store = Store(Path(os.environ.get("TOOLTRACKER_DB", "/var/lib/tooltracker/workshop.db")))
    reader = SerialUhfReader(config.reader_port, int(config.reader_power_dbm), config.band_mhz,
                             config.antenna_gain_dbi, config.cable_loss_db)
    run_workshop(config, reader, store, lambda: datetime.now(timezone.utc), time.sleep,
              on_round=_sync_hook(config, store))


def _sync_hook(config: Config, store: Store):  # pragma: no cover - needs network
    if not config.server_url:
        return None
    import requests
    from tooltracker.pi.sync import Syncer, sync_hook
    return sync_hook(Syncer(store, config.server_url, config.token, requests.Session()))


if __name__ == "__main__":
    main()
