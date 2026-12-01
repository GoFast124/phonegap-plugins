"""RFID reader interface, a fake for tests, and the serial UHF reader.

Australian rules (spec): UHF RFID on 920-926 MHz, at most 4 W EIRP (36 dBm).
EIRP = reader output + antenna gain - cable loss, so reader output is capped.
"""
from __future__ import annotations

from typing import Protocol

from tooltracker.core.models import Sighting

MAX_EIRP_DBM = 36.0
AU_BAND_MHZ = (920, 926)


def max_power_dbm(antenna_gain_dbi: float, cable_loss_db: float = 0.0,
                  max_eirp_dbm: float = MAX_EIRP_DBM) -> float:
    return max_eirp_dbm - antenna_gain_dbi + cable_loss_db


class RfidReader(Protocol):
    def read_round(self) -> list[Sighting]: ...


class FakeReader:
    def __init__(self, rounds: list[list[Sighting]]):
        self.rounds = list(rounds)

    def read_round(self) -> list[Sighting]:
        return self.rounds.pop(0) if self.rounds else []


class SerialUhfReader:
    """UHF reader module on a serial port.

    Settings are validated here, before any hardware is touched. The frame
    format is specific to the reader model that is bought: implement
    `_inventory_frames` from its protocol document (see docs/field-test.md).
    """

    def __init__(self, port: str, power_dbm: int, band_mhz: tuple[int, int],
                 antenna_gain_dbi: float = 6.0, cable_loss_db: float = 0.0, baud: int = 115200):
        cap = max_power_dbm(antenna_gain_dbi, cable_loss_db)
        if power_dbm > cap:
            raise ValueError(f"reader power {power_dbm} dBm exceeds the {cap:g} dBm cap "
                             f"for a {antenna_gain_dbi:g} dBi antenna (4 W EIRP limit)")
        lo, hi = band_mhz
        if lo < AU_BAND_MHZ[0] or hi > AU_BAND_MHZ[1] or lo > hi:
            raise ValueError(f"band {band_mhz} MHz is outside the Australian 920-926 MHz band")
        self.port, self.power_dbm, self.band_mhz, self.baud = port, power_dbm, band_mhz, baud
        self._serial = None

    def _open(self):
        if self._serial is None:
            import serial  # pyserial, installed with the `pi` extra
            self._serial = serial.Serial(self.port, self.baud, timeout=0.5)
            self._configure()
        return self._serial

    def _configure(self) -> None:
        raise NotImplementedError("set power and frequency using the chosen reader's protocol")

    def _inventory_frames(self) -> list[Sighting]:
        raise NotImplementedError("parse an inventory round using the chosen reader's protocol")

    def read_round(self) -> list[Sighting]:
        self._open()
        return self._inventory_frames()
