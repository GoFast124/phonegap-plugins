import itertools
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from tooltracker.core.models import Event, EventKind as K, Position
from tooltracker.server import admin, db
from tooltracker.server.api import create_app
from tooltracker.server.auth import hash_password, verify_password

from tests.conftest import T0, s

_ids = itertools.count()
NOW = T0 + s(7200)


@pytest.fixture
def env(tmp_path):
    path = tmp_path / "s.db"
    conn = db.connect(path)
    admin.main(["--db", str(path), "set-password", "--password", "hunter22"])
    app = create_app(path, tz="UTC", clock=lambda: NOW)
    return TestClient(app), conn


def login(client, pw="hunter22"):
    return client.post("/login", data={"password": pw}, follow_redirects=False)


def add(conn, kind, t, unit="truck-1", tag="A", pos=None, departed=None, dep_pos=None):
    db.insert_events(conn, [Event(f"w{next(_ids)}", unit, kind, tag, T0 + s(t), pos,
                                  T0 + s(departed) if departed is not None else None, dep_pos)])


def test_password_hashing():
    h = hash_password("secret")
    assert verify_password("secret", h) and not verify_password("nope", h)
    assert hash_password("secret") != h


def test_pages_redirect_to_login_when_anonymous(env):
    client, _ = env
    for path in ("/", "/tools", "/tools/add"):
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login"


def test_wrong_password_rejected(env):
    client, _ = env
    assert login(client, "wrong").status_code == 401
    assert client.get("/", follow_redirects=False).status_code == 303
    r = login(client)
    assert r.status_code == 303 and client.get("/").status_code == 200


def test_today_lists_open_incident_with_name_truck_times_and_pin_coordinates(env):
    client, conn = env
    db.add_tool(conn, "A", "Stihl saw")
    add(conn, K.INCIDENT, 0, unit="truck-2", pos=Position(-33.01, 151.02, T0),
        departed=3600, dep_pos=Position(-33.02, 151.0, T0))
    login(client)
    html = client.get("/").text
    assert "Stihl saw" in html and "truck-2" in html
    assert "01 Dec 08:00" in html and "01 Dec 09:00" in html
    assert 'data-lat="-33.01"' in html and 'data-lon="151.02"' in html


def test_today_shows_no_gps_fix_when_position_missing(env):
    client, conn = env
    add(conn, K.INCIDENT, 0, tag="B", departed=60)
    login(client)
    html = client.get("/").text
    assert "No GPS fix" in html and "B" in html


def test_resolved_incident_not_listed(env):
    client, conn = env
    db.add_tool(conn, "A", "Stihl saw")
    add(conn, K.INCIDENT, 0, departed=60)
    add(conn, K.DOOR_IN, 120, unit="workshop")
    add(conn, K.ROOM_SEEN, 130, unit="workshop")
    login(client)
    assert "Stihl saw" not in client.get("/").text


def test_today_shows_check_list(env):
    client, conn = env
    db.add_tool(conn, "C", "Hedge trimmer")
    add(conn, K.DOOR_IN, 0, unit="workshop", tag="C")
    login(client)
    html = client.get("/").text
    assert "Came in the door but not seen in the workshop" in html and "Hedge trimmer" in html


def test_tools_page_shows_location_text_per_tool(env):
    client, conn = env
    for tag, name in (("A", "Stihl saw"), ("B", "Shovel 3"), ("C", "Rake"), ("D", "Blower")):
        db.add_tool(conn, tag, name)
    add(conn, K.ENTERED, 0, unit="truck-3", tag="A")
    add(conn, K.ROOM_SEEN, 0, unit="workshop", tag="B")
    add(conn, K.REMOVED, 0, tag="C")
    login(client)
    html = client.get("/tools").text
    assert "Stihl saw" in html and "In truck-3" in html
    assert "Workshop" in html and "Unknown" in html
    assert "Blower" in html and "Never seen" in html


def test_add_tool_lists_recent_unregistered_tags_and_post_registers_name(env):
    client, conn = env
    db.add_tool(conn, "A", "Stihl saw")
    add(conn, K.ROOM_SEEN, 7200 - 60, unit="workshop", tag="NEW1")
    add(conn, K.ROOM_SEEN, 7200 - 3600, unit="workshop", tag="OLD9")
    add(conn, K.ROOM_SEEN, 7200 - 60, unit="workshop", tag="A")
    login(client)
    html = client.get("/tools/add").text
    assert "NEW1" in html and "OLD9" not in html and 'value="A"' not in html
    r = client.post("/tools/add", data={"tag_id": "NEW1", "name": "Pole saw"}, follow_redirects=False)
    assert r.status_code == 303
    assert db.registry(conn)["NEW1"] == "Pole saw"
    assert "NEW1" not in client.get("/tools/add").text


def test_add_tool_rejects_blank_name(env):
    client, conn = env
    login(client)
    r = client.post("/tools/add", data={"tag_id": "X", "name": "  "}, follow_redirects=False)
    assert r.status_code == 400 and "X" not in db.registry(conn)
