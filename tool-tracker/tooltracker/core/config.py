"""Configuration for Pi units, loaded from TOML with defaults from the spec."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass(frozen=True)
class Config:
    grace_s: float = 60
    alert_repeat_s: float = 30
    workshop_radius_m: float = 75
    leave_distance_m: float = 150
    speed_kmh: float = 8
    room_interval_s: float = 300
    door_debounce_s: float = 10
    workshop_lat: float = 0.0
    workshop_lon: float = 0.0
    unit_id: str = "truck-1"
    server_url: str = ""
    token: str = ""
    reader_power_dbm: float = 20
    antenna_gain_dbi: float = 6
    cable_loss_db: float = 0
    reader_port: str = "/dev/serial0"
    gps_port: str = "/dev/ttyUSB0"
    band_mhz: tuple[int, int] = (920, 926)


def load_config(path: Path | None) -> Config:
    if path is None:
        return Config()
    data = tomllib.loads(Path(path).read_text())
    known = {f.name for f in fields(Config)}
    kwargs = {k: v for k, v in data.items() if k in known}
    if "band_mhz" in kwargs:
        kwargs["band_mhz"] = tuple(kwargs["band_mhz"])
    return Config(**kwargs)
