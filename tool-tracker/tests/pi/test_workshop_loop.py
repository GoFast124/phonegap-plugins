from tooltracker.core.config import Config
from tooltracker.core.models import EventKind, Sighting
from tooltracker.pi.reader import FakeReader
from tooltracker.pi.store import Store
from tooltracker.pi.workshop_main import run_workshop

from tests.conftest import T0, s


def test_workshop_loop_stores_events_from_fake_reader(tmp_path):
    store = Store(tmp_path / "db")
    reader = FakeReader([
        [Sighting("A", "door_outer", T0)],
        [Sighting("A", "door_inner", T0 + s(2))],
        [Sighting("A", "room_1", T0 + s(4))],
    ])
    times = iter([T0, T0 + s(2), T0 + s(4)])
    run_workshop(Config(unit_id="workshop"), reader, store, lambda: next(times),
                 lambda _: None, max_rounds=3)
    assert [e.kind for e in store.pending()] == [EventKind.DOOR_IN, EventKind.ROOM_SEEN]


def test_workshop_loop_survives_reader_error(tmp_path):
    store = Store(tmp_path / "db")

    class Broken:
        def read_round(self):
            raise OSError("gone")

    times = iter([T0, T0 + s(2)])
    run_workshop(Config(unit_id="workshop"), Broken(), store, lambda: next(times),
                 lambda _: None, max_rounds=2)
    assert store.pending() == []
