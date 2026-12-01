import pytest
from fastapi.testclient import TestClient

from tooltracker.core.models import Event, EventKind, Position
from tooltracker.server import db
from tooltracker.server.api import create_app

from tests.conftest import T0, s


@pytest.fixture
def env(tmp_path):
    path = tmp_path / "server.db"
    conn = db.connect(path)
    token = db.add_unit(conn, "truck-1")
    db.add_unit(conn, "truck-2")
    return TestClient(create_app(path)), conn, {"Authorization": f"Bearer {token}"}


def ev(i, unit="truck-1", **kw):
    return Event(f"e{i}", unit, EventKind.REMOVED, "A", T0 + s(i), **kw)


def post(client, headers, events):
    return client.post("/api/v1/events", json={"events": [e.to_json() for e in events]},
                       headers=headers)


def test_health(env):
    client, _, _ = env
    assert client.get("/health").status_code == 200


def test_post_events_requires_valid_token(env):
    client, _, _ = env
    assert post(client, {}, [ev(1)]).status_code == 401
    assert post(client, {"Authorization": "Bearer nope"}, [ev(1)]).status_code == 401


def test_duplicate_event_ids_are_counted_not_stored_twice(env):
    client, conn, h = env
    assert post(client, h, [ev(1), ev(2)]).json() == {"accepted": 2, "duplicates": 0}
    assert post(client, h, [ev(1), ev(2), ev(3)]).json() == {"accepted": 1, "duplicates": 2}
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 3


def test_event_roundtrip_preserves_position_and_departure_fields(env):
    client, conn, h = env
    e = Event("x", "truck-1", EventKind.INCIDENT, "A", T0, Position(-33.0, 151.0, T0, 3.0),
              departed_at=T0 + s(60), departed_position=Position(-33.01, 151.0, T0 + s(60)),
              clock_synced=False)
    post(client, h, [e])
    assert db.all_events(conn) == [e]


def test_registry_returns_tag_names(env):
    client, conn, h = env
    db.add_tool(conn, "A", "Stihl saw")
    assert client.get("/api/v1/registry", headers=h).json() == {"tags": {"A": "Stihl saw"}}
    assert client.get("/api/v1/registry").status_code == 401


def test_unit_id_in_events_must_match_token_owner(env):
    client, conn, h = env
    assert post(client, h, [ev(1, unit="truck-2")]).status_code == 403
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
