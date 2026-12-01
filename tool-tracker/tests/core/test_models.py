from datetime import timedelta

from tooltracker.core.config import load_config
from tooltracker.core.models import Event, EventKind, Position

from tests.conftest import T0


def test_event_json_roundtrip_preserves_positions_and_departure():
    ev = Event(
        event_id="e1", unit_id="truck-1", kind=EventKind.INCIDENT, tag_id="A",
        at=T0, position=Position(-33.0, 151.0, T0, 4.5),
        departed_at=T0 + timedelta(minutes=5),
        departed_position=Position(-33.01, 151.0, T0 + timedelta(minutes=5)),
        clock_synced=False,
    )
    assert Event.from_json(ev.to_json()) == ev


def test_event_json_roundtrip_without_positions():
    ev = Event(event_id="e2", unit_id="workshop", kind=EventKind.DOOR_IN, tag_id="B", at=T0)
    assert Event.from_json(ev.to_json()) == ev


def test_load_config_defaults():
    c = load_config(None)
    assert c.grace_s == 60 and c.alert_repeat_s == 30
    assert c.workshop_radius_m == 75 and c.leave_distance_m == 150
    assert c.speed_kmh == 8 and c.room_interval_s == 300 and c.door_debounce_s == 10
    assert c.band_mhz == (920, 926)


def test_load_config_overrides(tmp_path):
    f = tmp_path / "c.toml"
    f.write_text('grace_s = 90\nunit_id = "truck-2"\nband_mhz = [920, 925]\n')
    c = load_config(f)
    assert c.grace_s == 90 and c.unit_id == "truck-2" and c.band_mhz == (920, 925)
    assert c.alert_repeat_s == 30
