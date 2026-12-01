from tooltracker.core.config import Config
from tooltracker.core.departure import DepartureMonitor
from tooltracker.core.engine import TruckEngine
from tooltracker.core.models import EventKind, Position

from tests.conftest import T0, s

CFG = Config(workshop_lat=-33.0, workshop_lon=151.0)
SITE = Position(-33.01, 151.0, T0)
NEAR = Position(-33.0105, 151.0, T0)     # about 55 m from SITE
AWAY = Position(-33.0125, 151.0, T0)     # about 280 m from SITE


def setup(out=("A",)):
    """Engine with tools seen at SITE at T0; `out` tools removed by T0+61."""
    eng = TruckEngine("truck-1", CFG)
    eng.set_registry({"A", "B"})
    eng.observe({"A", "B"}, T0, SITE)
    eng.observe({"A", "B"} - set(out), T0 + s(61), SITE)
    return eng, DepartureMonitor(eng, CFG)


START = T0 + s(100)


def test_ignition_on_with_tool_out_sounds_then_repeats_every_30s():
    eng, mon = setup()
    assert mon.update(START - s(1), SITE, False, False).sound is False
    st = mon.update(START, SITE, True, False)
    assert st.sound is True and st.missing == ["A"]
    assert mon.update(START + s(29), SITE, True, False).sound is False
    assert mon.update(START + s(30), SITE, True, False).sound is True


def test_ack_silences_buzzer_but_incident_still_raised_when_truck_leaves():
    eng, mon = setup()
    mon.update(START, SITE, True, False)
    assert mon.update(START + s(5), SITE, True, True).sound is False
    assert mon.update(START + s(40), NEAR, True, False).sound is False
    st = mon.update(START + s(60), AWAY, True, False)
    assert [e.kind for e in st.incidents] == [EventKind.INCIDENT]


def test_tool_returned_before_leaving_clears_alert_and_no_incident():
    eng, mon = setup()
    mon.update(START, SITE, True, False)
    eng.observe({"A", "B"}, START + s(10), SITE)
    st = mon.update(START + s(10), SITE, True, False)
    assert st.sound is False and st.missing == []
    st = mon.update(START + s(60), AWAY, True, False)
    assert st.incidents == [] and st.sound is False


def test_moving_over_150m_emits_one_incident_per_tool_with_removal_and_departure_fields():
    eng, mon = setup(out=("A", "B"))
    mon.update(START, SITE, True, False)
    assert mon.update(START + s(20), NEAR, True, False).incidents == []
    st = mon.update(START + s(60), AWAY, True, False)
    assert sorted(e.tag_id for e in st.incidents) == ["A", "B"]
    inc = st.incidents[0]
    assert inc.kind == EventKind.INCIDENT and inc.unit_id == "truck-1"
    assert inc.at == T0 and inc.position == SITE
    assert inc.departed_at == START + s(60) and inc.departed_position == AWAY
    assert st.sound is False
    assert mon.update(START + s(90), AWAY, True, False).incidents == []


def test_lost_tool_not_alerted_or_reported_again_at_next_departure():
    eng, mon = setup()
    mon.update(START, SITE, True, False)
    mon.update(START + s(60), AWAY, True, False)
    mon.update(START + s(600), AWAY, False, False)
    st = mon.update(START + s(3600), AWAY, True, False)
    assert st.sound is False and st.missing == []
    later = mon.update(START + s(3700), SITE, True, False)
    assert later.incidents == []


def test_speed_fallback_when_ignition_none():
    eng, mon = setup()
    slow = Position(SITE.lat, SITE.lon, START, speed_kmh=7)
    assert mon.update(START, slow, None, False).sound is False
    fast = Position(SITE.lat, SITE.lon, START, speed_kmh=9)
    assert mon.update(START + s(1), fast, None, False).sound is True


def test_no_gps_fix_at_departure_still_alerts_and_incident_has_no_departed_position():
    eng = TruckEngine("truck-1", CFG)
    eng.set_registry({"A"})
    eng.observe({"A"}, T0, None)
    eng.observe(set(), T0 + s(61), None)
    mon = DepartureMonitor(eng, CFG)
    assert mon.update(START, None, True, False).sound is True
    assert mon.update(START + s(30), None, True, False).incidents == []
    st = mon.update(START + s(61), None, True, False)
    assert len(st.incidents) == 1
    assert st.incidents[0].position is None and st.incidents[0].departed_position is None


def test_nothing_out_means_no_sound_no_incident():
    eng, mon = setup(out=())
    assert mon.update(START, SITE, True, False).sound is False
    st = mon.update(START + s(60), AWAY, True, False)
    assert st.sound is False and st.incidents == []


def test_ignition_off_before_leaving_cancels_departure():
    eng, mon = setup()
    mon.update(START, SITE, True, False)
    assert mon.update(START + s(30), SITE, False, False).sound is False
    assert mon.update(START + s(60), SITE, False, False).sound is False


def test_tool_out_shortly_before_ignition_alerts_once_truck_moves():
    eng = TruckEngine("truck-1", CFG)
    eng.set_registry({"A"})
    eng.observe({"A"}, T0, SITE)
    mon = DepartureMonitor(eng, CFG)
    assert mon.update(T0 + s(20), SITE, True, False).sound is False   # still within grace
    eng.observe(set(), T0 + s(61), SITE)                                # now counts as out
    assert mon.update(T0 + s(61), SITE, True, False).sound is False   # idling: stay quiet
    assert mon.update(T0 + s(70), NEAR, True, False).sound is True    # moving off: warn
    st = mon.update(T0 + s(90), AWAY, True, False)
    assert [e.tag_id for e in st.incidents] == ["A"]
    assert st.incidents[0].departed_position == AWAY


def test_tool_out_while_idling_is_silent_until_moving_then_not_alerted_at_next_site():
    eng = TruckEngine("truck-1", CFG)
    eng.set_registry({"A"})
    eng.observe({"A"}, T0, SITE)
    mon = DepartureMonitor(eng, CFG)
    mon.update(T0 + s(1), SITE, True, False)                            # ignition on, nothing out
    eng.observe(set(), T0 + s(300), SITE)                               # removed while idling
    for t in (300, 400, 500):
        assert mon.update(T0 + s(t), SITE, True, False).sound is False
    assert mon.update(T0 + s(510), NEAR, True, False).sound is True
    assert len(mon.update(T0 + s(530), AWAY, True, False).incidents) == 1
    mon.update(T0 + s(2000), AWAY, False, False)
    assert mon.update(T0 + s(2100), AWAY, True, False).sound is False   # next site: no stale alarm


def test_fast_speed_counts_as_moving_for_late_removal():
    eng = TruckEngine("truck-1", CFG)
    eng.set_registry({"A"})
    eng.observe({"A"}, T0, SITE)
    mon = DepartureMonitor(eng, CFG)
    mon.update(T0, SITE, True, False)
    eng.observe(set(), T0 + s(61), SITE)
    fast = Position(SITE.lat, SITE.lon, T0, speed_kmh=12)
    assert mon.update(T0 + s(62), fast, True, False).sound is True
