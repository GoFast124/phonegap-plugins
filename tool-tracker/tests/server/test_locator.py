import itertools

import pytest

from tooltracker.core.models import Event, EventKind as K, Position
from tooltracker.server import db
from tooltracker.server.locator import check_list, locate, open_incidents

from tests.conftest import T0, s

SITE = Position(-33.01, 151.0, T0)
_ids = itertools.count()


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "s.db")


def add(conn, kind, t, unit="truck-1", tag="A", pos=None, departed=None):
    e = Event(f"e{next(_ids)}", unit, kind, tag, T0 + s(t), pos,
              departed_at=T0 + s(departed) if departed is not None else None)
    db.insert_events(conn, [e])
    return e


def test_unknown_tag_has_no_location(conn):
    assert locate(conn, "A") is None


def test_entered_means_truck(conn):
    add(conn, K.ENTERED, 0, unit="truck-2")
    loc = locate(conn, "A")
    assert (loc.kind, loc.unit_id, loc.since) == ("truck", "truck-2", T0)


def test_removed_means_unknown_with_last_position(conn):
    add(conn, K.ENTERED, 0)
    add(conn, K.REMOVED, 10, pos=SITE)
    loc = locate(conn, "A")
    assert (loc.kind, loc.position) == ("unknown", SITE)


def test_door_in_workshop_door_out_unknown(conn):
    add(conn, K.DOOR_IN, 0, unit="workshop")
    assert locate(conn, "A").kind == "workshop"
    add(conn, K.DOOR_OUT, 10, unit="workshop")
    assert locate(conn, "A").kind == "unknown"


def test_unloaded_means_workshop(conn):
    add(conn, K.ENTERED, 0)
    add(conn, K.UNLOADED, 10)
    assert locate(conn, "A").kind == "workshop"


def test_truck_wins_when_room_sees_tool_within_120s_of_truck_entered(conn):
    add(conn, K.ENTERED, 0)
    add(conn, K.ROOM_SEEN, 60, unit="workshop")
    assert (locate(conn, "A").kind, locate(conn, "A").unit_id) == ("truck", "truck-1")


def test_truck_wins_while_truck_still_holds_the_tool_even_much_later(conn):
    add(conn, K.ENTERED, 0)
    add(conn, K.ROOM_SEEN, 7200, unit="workshop")
    assert locate(conn, "A").kind == "truck"


def test_room_seen_after_unloaded_means_workshop(conn):
    add(conn, K.ENTERED, 0)
    add(conn, K.UNLOADED, 100)
    add(conn, K.ROOM_SEEN, 221, unit="workshop")
    assert locate(conn, "A").kind == "workshop"


def test_door_out_then_entered_means_truck(conn):
    add(conn, K.DOOR_OUT, 0, unit="workshop")
    add(conn, K.ENTERED, 20)
    assert locate(conn, "A").kind == "truck"


def test_open_incidents_clear_on_later_entered_door_in_or_room_seen(conn):
    inc = add(conn, K.INCIDENT, 0, pos=SITE, departed=60)
    add(conn, K.INCIDENT, 0, tag="B", departed=60)
    add(conn, K.INCIDENT, 0, tag="C", departed=60)
    add(conn, K.INCIDENT, 0, tag="D", departed=60)
    add(conn, K.ENTERED, 30, tag="B")              # before departure: does not clear
    add(conn, K.ENTERED, 4000, tag="C")
    add(conn, K.DOOR_IN, 4000, unit="workshop", tag="D")
    assert sorted(e.tag_id for e in open_incidents(conn)) == ["A", "B"]
    assert [e for e in open_incidents(conn) if e.tag_id == "A"] == [inc]
    add(conn, K.ROOM_SEEN, 5000, unit="workshop", tag="B")
    assert [e.tag_id for e in open_incidents(conn)] == ["A"]


def test_check_list_flags_door_in_without_room_seen_after_30min_only(conn):
    add(conn, K.DOOR_IN, 0, unit="workshop", tag="A")
    add(conn, K.DOOR_IN, 0, unit="workshop", tag="B")
    add(conn, K.ROOM_SEEN, 60, unit="workshop", tag="B")
    add(conn, K.DOOR_IN, 1500, unit="workshop", tag="C")
    assert check_list(conn, T0 + s(1801)) == ["A"]


def test_incident_cleared_when_tool_is_held_by_another_truck(conn):
    add(conn, K.ENTERED, 0, unit="truck-1")
    add(conn, K.ENTERED, 65, unit="truck-2")                # moved to truck-2 at the site
    add(conn, K.INCIDENT, 60, unit="truck-1", departed=1200)
    assert open_incidents(conn) == []


def test_incident_not_cleared_by_same_truck_entry_before_removal(conn):
    add(conn, K.ENTERED, 0, unit="truck-1")
    add(conn, K.INCIDENT, 60, unit="truck-1", departed=1200)
    assert len(open_incidents(conn)) == 1


def test_incident_cleared_by_door_out(conn):
    add(conn, K.INCIDENT, 0, departed=60)
    add(conn, K.DOOR_OUT, 4000, unit="workshop")
    assert open_incidents(conn) == []
