"""Distance helpers."""
from __future__ import annotations

import math

from tooltracker.core.models import Position

EARTH_RADIUS_M = 6_371_000


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def distance_m(a: Position, b: Position) -> float:
    return _haversine(a.lat, a.lon, b.lat, b.lon)


def in_zone(p: Position, lat: float, lon: float, radius_m: float) -> bool:
    return _haversine(p.lat, p.lon, lat, lon) <= radius_m
