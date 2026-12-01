from tooltracker.core.config import Config
from tooltracker.core.door import DoorDirectionDetector, RoomScanner
from tooltracker.core.models import EventKind, Sighting

from tests.conftest import T0, s

CFG = Config(unit_id="workshop")


def sg(tag, ant, t):
    return Sighting(tag, ant, T0 + s(t))


def det():
    return DoorDirectionDetector("workshop", CFG)


def test_outer_then_inner_is_door_in():
    d = det()
    assert d.observe([sg("A", "door_outer", 0)], T0) == []
    ev = d.observe([sg("A", "door_inner", 2)], T0 + s(2))
    assert [(e.kind, e.tag_id, e.unit_id, e.at) for e in ev] == \
        [(EventKind.DOOR_IN, "A", "workshop", T0 + s(2))]


def test_inner_then_outer_is_door_out():
    d = det()
    d.observe([sg("A", "door_inner", 0)], T0)
    assert [e.kind for e in d.observe([sg("A", "door_outer", 1)], T0 + s(1))] == [EventKind.DOOR_OUT]


def test_both_antennas_in_one_round_ordered_by_seen_time():
    d = det()
    ev = d.observe([sg("A", "door_inner", 1), sg("A", "door_outer", 0)], T0 + s(1))
    assert [e.kind for e in ev] == [EventKind.DOOR_IN]


def test_single_antenna_only_emits_nothing():
    d = det()
    for t in range(0, 20, 2):
        assert d.observe([sg("A", "door_outer", t)], T0 + s(t)) == []


def test_second_antenna_after_window_starts_new_pass():
    d = det()
    d.observe([sg("A", "door_outer", 0)], T0)
    assert d.observe([sg("A", "door_inner", 6)], T0 + s(6)) == []


def test_two_tags_in_same_pass_each_get_one_event():
    d = det()
    d.observe([sg("A", "door_outer", 0), sg("B", "door_outer", 0)], T0)
    ev = d.observe([sg("A", "door_inner", 1), sg("B", "door_inner", 1)], T0 + s(1))
    assert sorted((e.tag_id, e.kind) for e in ev) == [("A", EventKind.DOOR_IN), ("B", EventKind.DOOR_IN)]


def test_repeat_reads_within_debounce_emit_once():
    d = det()
    d.observe([sg("A", "door_outer", 0)], T0)
    d.observe([sg("A", "door_inner", 1)], T0 + s(1))
    assert d.observe([sg("A", "door_outer", 2)], T0 + s(2)) == []
    assert d.observe([sg("A", "door_inner", 3)], T0 + s(3)) == []
    assert d.observe([sg("A", "door_inner", 12)], T0 + s(12)) == []
    ev = d.observe([sg("A", "door_outer", 13)], T0 + s(13))
    assert [e.kind for e in ev] == [EventKind.DOOR_OUT]


def test_room_antennas_ignored_by_door_detector():
    d = det()
    assert d.observe([sg("A", "room_1", 0), sg("A", "door_inner", 1)], T0 + s(1)) == []


def test_room_scanner_reports_arrival_only_while_tool_stays_in_room():
    r = RoomScanner("workshop", CFG)
    assert [e.kind for e in r.observe([sg("A", "room_1", 0)], T0)] == [EventKind.ROOM_SEEN]
    for t in range(100, 1100, 100):
        assert r.observe([sg("A", "room_2", t)], T0 + s(t)) == []
    assert r.observe([sg("A", "door_inner", 1200)], T0 + s(1200)) == []


def test_room_scanner_reports_again_after_300s_absence():
    r = RoomScanner("workshop", CFG)
    r.observe([sg("A", "room_1", 0)], T0)
    assert r.observe([sg("A", "room_1", 299)], T0 + s(299)) == []
    assert len(r.observe([sg("A", "room_1", 600)], T0 + s(600))) == 1
