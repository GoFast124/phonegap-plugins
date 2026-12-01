from tooltracker.core.models import Position, Sighting
from tooltracker.pi.gps import FakeGps
from tooltracker.pi.io import FakeAckButton, FakeAlerter, FakeIgnition
from tooltracker.pi.reader import FakeReader

from tests.conftest import T0


def test_fake_reader_returns_scripted_rounds_then_empty():
    r = FakeReader([[Sighting("A", "a", T0)], []])
    assert [x.tag_id for x in r.read_round()] == ["A"]
    assert r.read_round() == []
    assert r.read_round() == []


def test_fake_gps_reports_position_and_time():
    g = FakeGps()
    assert g.latest() is None and g.has_time() is False
    g.position = Position(1, 2, T0)
    g.time_ok = True
    assert g.latest() == Position(1, 2, T0) and g.has_time()


def test_fake_io():
    ign, btn = FakeIgnition(), FakeAckButton()
    assert ign.is_on() is False and btn.pressed() is False
    ign.on, btn.down = True, True
    assert ign.is_on() and btn.pressed()


def test_fake_alerter_records_sound_and_clear():
    a = FakeAlerter()
    a.sound(["Stihl saw"])
    a.clear()
    assert a.calls == [("sound", ["Stihl saw"]), ("clear", None)]
