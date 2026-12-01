import pytest

from tooltracker.core.models import Sighting
from tooltracker.pi.diagnose import TagStats, summarize
from tooltracker.pi.reader import SerialUhfReader, max_power_dbm

from tests.conftest import T0


def test_max_power_dbm_9dbi_antenna_is_27():
    assert max_power_dbm(9.0) == 27.0


def test_max_power_dbm_counts_cable_loss():
    assert max_power_dbm(9.0, cable_loss_db=2.0) == 29.0


def test_reader_rejects_power_over_eirp_limit():
    with pytest.raises(ValueError):
        SerialUhfReader("/dev/null", 30, (920, 926), antenna_gain_dbi=9.0)


def test_reader_rejects_band_outside_australia():
    with pytest.raises(ValueError):
        SerialUhfReader("/dev/null", 20, (902, 928), antenna_gain_dbi=6.0)


def test_reader_accepts_legal_settings_without_opening_port():
    r = SerialUhfReader("/dev/does-not-exist", 27, (920, 926), antenna_gain_dbi=9.0)
    assert r.power_dbm == 27


def test_summarize_counts_reads_and_mean_rssi():
    rounds = [
        [Sighting("A", "ant1", T0, -50.0), Sighting("B", "ant1", T0, None)],
        [Sighting("A", "ant1", T0, -60.0)],
        [],
    ]
    assert summarize(rounds) == {"A": TagStats(2, -55.0), "B": TagStats(1, None)}
