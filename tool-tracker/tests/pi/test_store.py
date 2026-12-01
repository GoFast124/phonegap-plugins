from tooltracker.core.engine import EngineState
from tooltracker.core.models import Event, EventKind, Position
from tooltracker.pi.store import Store

from tests.conftest import T0, s


def ev(i, kind=EventKind.ENTERED):
    return Event(f"e{i}", "truck-1", kind, "A", T0 + s(i), Position(-33.0, 151.0, T0))


def test_pending_returns_oldest_first_and_respects_limit(tmp_path):
    st = Store(tmp_path / "db")
    st.add_events([ev(3), ev(1), ev(2)])
    assert [e.event_id for e in st.pending()] == ["e3", "e1", "e2"]
    assert [e.event_id for e in st.pending(limit=2)] == ["e3", "e1"]
    assert st.pending()[0] == ev(3)


def test_mark_sent_hides_events_from_pending(tmp_path):
    st = Store(tmp_path / "db")
    st.add_events([ev(1), ev(2)])
    st.mark_sent(["e1"])
    assert [e.event_id for e in st.pending()] == ["e2"]


def test_adding_same_event_twice_keeps_one(tmp_path):
    st = Store(tmp_path / "db")
    st.add_events([ev(1)])
    st.add_events([ev(1)])
    assert len(st.pending()) == 1


def test_events_survive_reopen_without_close(tmp_path):
    st = Store(tmp_path / "db")
    st.add_events([ev(1)])
    st.save_state(EngineState(out={"A": (T0, None)}))
    st2 = Store(tmp_path / "db")
    assert [e.event_id for e in st2.pending()] == ["e1"]
    assert st2.load_state().out == {"A": (T0, None)}


def test_state_roundtrip_and_none_when_empty(tmp_path):
    st = Store(tmp_path / "db")
    assert st.load_state() is None
    state = EngineState(in_truck={"B": (T0, Position(1, 2, T0))}, lost={"C": (T0, None)})
    st.save_state(state)
    assert st.load_state() == state


def test_registry_roundtrip_replaces_previous(tmp_path):
    st = Store(tmp_path / "db")
    assert st.load_registry() == {}
    st.save_registry({"A": "Stihl saw", "B": "Shovel 3"})
    st.save_registry({"A": "Stihl saw"})
    assert st.load_registry() == {"A": "Stihl saw"}


def test_mark_failed_removes_from_pending(tmp_path):
    st = Store(tmp_path / "db")
    st.add_events([ev(1), ev(2)])
    st.mark_failed(["e1"])
    assert [e.event_id for e in st.pending()] == ["e2"]
    assert st.failed_count() == 1


def test_prune_sent_keeps_unsent_and_recent_sent(tmp_path):
    st = Store(tmp_path / "db")
    st.add_events([ev(i) for i in range(10)])
    st.mark_sent([f"e{i}" for i in range(8)])
    st.prune_sent(keep=3)
    rows = st.conn.execute("SELECT event_id FROM outbox ORDER BY seq").fetchall()
    assert [r[0] for r in rows] == ["e5", "e6", "e7", "e8", "e9"]
