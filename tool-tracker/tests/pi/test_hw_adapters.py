import sys
import types

from tooltracker.pi.io import GpioAckButton


class FakeButton:
    def __init__(self):
        self.when_pressed = None
        self.is_pressed = False


def test_ack_button_latches_short_press_between_rounds():
    hw = FakeButton()
    btn = GpioAckButton(button=hw)
    assert btn.pressed() is False
    hw.when_pressed()                 # press and release between two loop rounds
    assert btn.pressed() is True
    assert btn.pressed() is False


def _fake_gpsd(packet=None, error=None):
    mod = types.ModuleType("gpsd")
    mod.connect = lambda *a, **k: None

    def get_current():
        if error:
            raise error
        return packet
    mod.get_current = get_current
    return mod


def test_gpsd_source_returns_none_on_fix_without_time(monkeypatch):
    pkt = types.SimpleNamespace(mode=3, lat=-33.0, lon=151.0, time="", hspeed=1.0)
    monkeypatch.setitem(sys.modules, "gpsd", _fake_gpsd(pkt))
    from tooltracker.pi.gps import GpsdSource
    assert GpsdSource().latest() is None


def test_gpsd_source_returns_none_on_broken_packet(monkeypatch):
    pkt = types.SimpleNamespace(mode=3, lat=-33.0, lon=151.0, time="garbage")
    monkeypatch.setitem(sys.modules, "gpsd", _fake_gpsd(pkt))
    from tooltracker.pi.gps import GpsdSource
    assert GpsdSource().latest() is None


def test_gpsd_source_parses_good_fix(monkeypatch):
    pkt = types.SimpleNamespace(mode=3, lat=-33.0, lon=151.0, time="2026-12-01T08:00:00.000Z",
                                hspeed=2.0)
    monkeypatch.setitem(sys.modules, "gpsd", _fake_gpsd(pkt))
    from tooltracker.pi.gps import GpsdSource
    p = GpsdSource().latest()
    assert (p.lat, p.lon, round(p.speed_kmh, 1)) == (-33.0, 151.0, 7.2)
