"""Main loop of the truck unit: read tags, track tools, warn the crew."""
from __future__ import annotations

import logging
import os
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from tooltracker.core.config import Config, load_config
from tooltracker.core.departure import DepartureMonitor
from tooltracker.core.engine import TruckEngine
from tooltracker.pi.gps import GpsSource
from tooltracker.pi.io import AckButton, Alerter, Ignition
from tooltracker.pi.reader import RfidReader
from tooltracker.pi.store import Store

log = logging.getLogger(__name__)
ROUND_S = 2.0


def run_truck(config: Config, reader: RfidReader, gps: GpsSource, ignition: Ignition,
              button: AckButton, alerter: Alerter, store: Store,
              clock: Callable[[], datetime], sleep: Callable[[float], None],
              max_rounds: int | None = None,
              on_round: Callable[[datetime], None] | None = None) -> None:
    engine = TruckEngine(config.unit_id, config)
    state = store.load_state()
    if state is not None:
        engine.restore(state, clock())
    monitor = DepartureMonitor(engine, config)
    alerting = False
    rounds = 0
    while max_rounds is None or rounds < max_rounds:
        rounds += 1
        now = clock()
        registry = store.load_registry()
        engine.set_registry(set(registry))
        position = gps.latest()
        events = []
        try:
            tags = {sg.tag_id for sg in reader.read_round()}
        except Exception:
            # A reader fault must not look like every tool leaving the truck.
            log.exception("reader failed; skipping this round")
        else:
            events = engine.observe(tags, now, position)
        status = monitor.update(now, position, ignition.is_on(), button.pressed())
        synced = gps.has_time()
        events = [replace(e, clock_synced=synced) for e in events + status.incidents]
        if events:
            store.add_events(events)
        store.save_state(engine.snapshot())
        if status.sound:
            alerter.sound([registry.get(t) or t for t in status.missing])
            alerting = True
        elif alerting and not status.missing:
            alerter.clear()
            alerting = False
        if on_round is not None:
            on_round(now)
        sleep(ROUND_S)


def main() -> None:  # pragma: no cover - wires real hardware
    from tooltracker.pi.gps import GpsdSource
    from tooltracker.pi.io import GpioAckButton, GpioIgnition, OledAlerter
    from tooltracker.pi.reader import SerialUhfReader
    logging.basicConfig(level=logging.INFO)
    config = load_config(Path(os.environ.get("TOOLTRACKER_CONFIG", "/etc/tooltracker.toml")))
    store = Store(Path(os.environ.get("TOOLTRACKER_DB", "/var/lib/tooltracker/truck.db")))
    reader = SerialUhfReader(config.reader_port, int(config.reader_power_dbm), config.band_mhz,
                             config.antenna_gain_dbi, config.cable_loss_db)
    run_truck(config, reader, GpsdSource(), GpioIgnition(), GpioAckButton(), OledAlerter(),
              store, lambda: datetime.now(timezone.utc), time.sleep,
              on_round=_sync_hook(config, store))


def _sync_hook(config: Config, store: Store):  # pragma: no cover - needs network
    if not config.server_url:
        return None
    import requests
    from tooltracker.pi.sync import Syncer, sync_hook
    return sync_hook(Syncer(store, config.server_url, config.token, requests.Session()))


if __name__ == "__main__":
    main()
