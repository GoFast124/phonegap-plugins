from tooltracker.core.config import Config
from tooltracker.core.engine import EngineState, TruckEngine
from tooltracker.core.models import EventKind, Position

from tests.conftest import T0, s

CFG = Config(workshop_lat=-33.0, workshop_lon=151.0)
SITE = Position(-33.01, 151.0, T0)       # about 1.1 km from the workshop
SITE2 = Position(-33.02, 151.0, T0)
HOME = Position(-33.0002, 151.0, T0)     # about 22 m from the workshop


def kinds(events):
    return [e.kind for e in events]


def make(tags=("A", "B")):
    eng = TruckEngine("truck-1", CFG)
    eng.set_registry(set(tags))
    return eng


def test_first_sighting_emits_entered():
    eng = make()
    ev = eng.observe({"A"}, T0, SITE)
    assert kinds(ev) == [EventKind.ENTERED]
    assert ev[0].tag_id == "A" and ev[0].unit_id == "truck-1" and ev[0].at == T0


def test_unseen_59s_stays_in_truck():
    eng = make()
    eng.observe({"A"}, T0, SITE)
    assert eng.observe(set(), T0 + s(59), SITE) == []
    assert eng.out_tags() == set()


def test_unseen_61s_emits_removed_with_last_seen_time_and_position():
    eng = make()
    eng.observe({"A"}, T0, SITE)
    ev = eng.observe(set(), T0 + s(61), SITE2)
    assert kinds(ev) == [EventKind.REMOVED]
    assert ev[0].at == T0 and ev[0].position == SITE
    assert eng.out_tags() == {"A"}
    assert eng.removal_of("A") == (T0, SITE)


def test_removed_only_once():
    eng = make()
    eng.observe({"A"}, T0, SITE)
    eng.observe(set(), T0 + s(61), SITE)
    assert eng.observe(set(), T0 + s(120), SITE) == []


def test_reseen_emits_entered_and_clears_out():
    eng = make()
    eng.observe({"A"}, T0, SITE)
    eng.observe(set(), T0 + s(61), SITE)
    ev = eng.observe({"A"}, T0 + s(300), SITE)
    assert kinds(ev) == [EventKind.ENTERED]
    assert eng.out_tags() == set() and eng.removal_of("A") is None


def test_removal_inside_workshop_zone_is_unloaded_not_out():
    eng = make()
    eng.observe({"A"}, T0, HOME)
    ev = eng.observe(set(), T0 + s(61), HOME)
    assert kinds(ev) == [EventKind.UNLOADED]
    assert eng.out_tags() == set()


def test_unregistered_tag_is_ignored():
    eng = make()
    assert eng.observe({"Z"}, T0, SITE) == []
    assert eng.observe(set(), T0 + s(61), SITE) == []


def test_position_none_uses_last_good_fix():
    eng = make()
    eng.observe(set(), T0, SITE)
    eng.observe({"A"}, T0 + s(5), None)
    ev = eng.observe(set(), T0 + s(70), None)
    assert ev[0].kind == EventKind.REMOVED and ev[0].position == SITE


def test_never_any_fix_gives_position_none_without_error():
    eng = make()
    eng.observe({"A"}, T0, None)
    ev = eng.observe(set(), T0 + s(61), None)
    assert ev[0].kind == EventKind.REMOVED and ev[0].position is None
    assert eng.out_tags() == {"A"}


def test_mark_lost_excludes_from_out_tags_and_reseen_reenters():
    eng = make()
    eng.observe({"A"}, T0, SITE)
    eng.observe(set(), T0 + s(61), SITE)
    eng.mark_lost({"A"})
    assert eng.out_tags() == set()
    assert eng.removal_of("A") == (T0, SITE)
    ev = eng.observe({"A"}, T0 + s(999), SITE)
    assert kinds(ev) == [EventKind.ENTERED] and eng.removal_of("A") is None


def test_restore_keeps_out_tags_and_gives_in_truck_tags_fresh_grace():
    eng = make()
    eng.observe({"A", "B"}, T0, SITE)
    eng.observe({"B"}, T0 + s(61), SITE)      # A removed
    state = EngineState.from_json(eng.snapshot().to_json())
    later = T0 + s(3600)
    eng2 = make()
    eng2.restore(state, later)
    assert eng2.out_tags() == {"A"}
    assert eng2.observe(set(), later + s(30), SITE) == []
    ev = eng2.observe(set(), later + s(61), SITE)
    assert kinds(ev) == [EventKind.REMOVED] and ev[0].tag_id == "B"
