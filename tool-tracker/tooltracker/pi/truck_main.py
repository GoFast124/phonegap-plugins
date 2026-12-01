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
CLOCK_JUMP_S = 30
STATE_SAVE_S = 60


def run_truck(config: Config, reader: RfidReader, gps: GpsSource, ignition: Ignition,
              button: AckButton, alerter: Alerter, store: Store,
              clock: Callable[[], datetime], sleep: Callable[[float], None],
              max_rounds: int | None = None,
              on_round: Callable[[datetime], None] | None = None,
              clock_jump_s: float = CLOCK_JUMP_S) -> None:
    if config.workshop_lat == 0.0 and config.workshop_lon == 0.0:
        raise ValueError("set workshop_lat and workshop_lon in the config: without them "
                         "unloading at the workshop would alert every morning")
    engine = TruckEngine(config.unit_id, config)
    state = store.load_state()
    if state is not None:
        engine.restore(state, clock())
    monitor = DepartureMonitor(engine, config)
    alerting = False
    rounds = 0
    prev_now: datetime | None = None
    saved_key = None
    last_save: datetime | None = None
    while max_rounds is None or rounds < max_rounds:
        rounds += 1
        now = clock()
        if prev_now is not None:
            step = (now - prev_now).total_seconds()
            if step < 0 or step > clock_jump_s:
                # The clock was set (e.g. synced from GPS or the network). Give
                # tools in the truck a fresh grace period instead of counting the
                # jump as time without reads.
                log.warning("clock jumped %.0f s; restarting grace periods", step)
                engine.restore(engine.snapshot(), now)
        prev_now = now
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
        snap = engine.snapshot()
        key = (sorted(snap.in_truck), sorted(snap.out), sorted(snap.lost))
        if key != saved_key or last_save is None or \
                (now - last_save).total_seconds() >= STATE_SAVE_S:
            # Save when tools change state, otherwise at most every STATE_SAVE_S
            # (spares the SD card). After a restart, tools in the truck get a
            # fresh grace period anyway.
            store.save_state(snap)
            saved_key, last_save = key, now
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
