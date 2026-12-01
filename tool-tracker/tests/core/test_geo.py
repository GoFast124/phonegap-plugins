from tooltracker.core.geo import distance_m, in_zone
from tooltracker.core.models import Position

from tests.conftest import T0


def P(lat, lon):
    return Position(lat, lon, T0)


def test_distance_m_known_pair():
    assert 110 < distance_m(P(0, 0), P(0.001, 0)) < 112


def test_in_zone():
    assert in_zone(P(0, 0.0001), 0, 0, 75)
    assert not in_zone(P(0, 0.001), 0, 0, 75)
