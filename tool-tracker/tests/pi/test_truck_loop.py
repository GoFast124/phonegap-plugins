from tooltracker.core.config import Config
from tooltracker.core.models import EventKind, Position, Sighting
from tooltracker.pi.gps import FakeGps
from tooltracker.pi.io import FakeAckButton, FakeAlerter, FakeIgnition
from tooltracker.pi.store import Store
from tooltracker.pi.truck_main import run_truck

from tests.conftest import T0, s

CFG = Config(workshop_lat=-33.0, workshop_lon=151.0, unit_id="truck-1")
SITE = Position(-33.01, 151.0, T0)
AWAY = Position(-33.0125, 151.0, T0)


class Script:
    """Drives fakes from a per-round script: list of (seconds, tags, position, ignition)."""

    def __init__(self, steps, gps, ign):
        self.steps, self.gps, self.ign, self.i = steps, gps, ign, 0

    def sleep(self, _):
        self.i += 1

    def clock(self):
        t, _, pos, on = self.steps[self.i]
        self.gps.position, self.ign.on = pos, on
        return T0 + s(t)

    def reader(self):
        script = self

        class R:
            def read_round(self):
                tags = script.steps[script.i][1]
                if tags is None:
                    raise OSError("serial port gone")
                return [Sighting(t, "truck", T0) for t in tags]
        return R()


def run(store, steps, gps=None, alerter=None):
    gps = gps or FakeGps(time_ok=True)
    ign = FakeIgnition()
    alerter = alerter or FakeAlerter()
    sc = Script(steps, gps, ign)
    run_truck(CFG, sc.reader(), gps, ign, FakeAckButton(), alerter, store,
              sc.clock, sc.sleep, max_rounds=len(steps))
    return alerter


def kinds(store):
    return [e.kind for e in store.pending(1000)]


def test_loop_records_entered_removed_alert_and_incident(tmp_path):
    store = Store(tmp_path / "db")
    store.save_registry({"A": "Stihl saw"})
    alerter = run(store, [
        (0, {"A"}, SITE, False),
        (61, set(), SITE, False),
        (100, set(), SITE, True),
        (130, set(), SITE, True),
        (160, set(), AWAY, True),
    ])
    assert kinds(store) == [EventKind.ENTERED, EventKind.REMOVED, EventKind.INCIDENT]
    assert alerter.calls == [("sound", ["Stihl saw"]), ("sound", ["Stihl saw"]), ("clear", None)]


def test_loop_restart_keeps_out_tags(tmp_path):
    store = Store(tmp_path / "db")
    store.save_registry({"A": "Stihl saw"})
    run(store, [(0, {"A"}, SITE, False), (61, set(), SITE, False)])
    alerter = run(Store(tmp_path / "db"), [(500, set(), SITE, False), (501, set(), SITE, True)])
    assert alerter.calls == [("sound", ["Stihl saw"])]


def test_events_marked_unsynced_until_gps_has_time(tmp_path):
    store = Store(tmp_path / "db")
    store.save_registry({"A": "Stihl saw", "B": "Shovel"})
    gps = FakeGps(time_ok=False)
    run(store, [(0, {"A"}, None, False)], gps=gps)
    gps.time_ok = True
    run(store, [(1, {"A", "B"}, None, False)], gps=gps)
    assert [(e.tag_id, e.clock_synced) for e in store.pending()] == [("A", False), ("B", True)]


def test_loop_survives_reader_returning_nothing_and_gps_none(tmp_path):
    store = Store(tmp_path / "db")
    alerter = run(store, [(0, set(), None, None), (5, set(), None, None)])
    assert store.pending() == [] and alerter.calls == []


def test_reader_error_does_not_count_tools_as_removed(tmp_path):
    store = Store(tmp_path / "db")
    store.save_registry({"A": "Stihl saw"})
    run(store, [(0, {"A"}, SITE, False), (61, None, SITE, False), (90, None, SITE, False)])
    assert kinds(store) == [EventKind.ENTERED]


def test_unnamed_tag_shown_by_id(tmp_path):
    store = Store(tmp_path / "db")
    store.save_registry({"A": "Stihl saw"})
    run(store, [(0, {"A"}, SITE, False), (61, set(), SITE, False)])
    store.save_registry({"A": ""})
    alerter = run(store, [(70, set(), SITE, True)])
    assert alerter.calls == [("sound", ["A"])]
