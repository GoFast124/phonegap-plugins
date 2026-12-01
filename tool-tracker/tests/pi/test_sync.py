import pytest
from fastapi.testclient import TestClient

from tooltracker.core.models import Event, EventKind
from tooltracker.pi.store import Store
from tooltracker.pi.sync import Syncer, sync_hook
from tooltracker.server import db
from tooltracker.server.api import create_app

from tests.conftest import T0, s

BASE = "http://testserver"


@pytest.fixture
def env(tmp_path):
    conn = db.connect(tmp_path / "server.db")
    token = db.add_unit(conn, "truck-1")
    db.add_tool(conn, "A", "Stihl saw")
    client = TestClient(create_app(tmp_path / "server.db"))
    return client, conn, token, Store(tmp_path / "pi.db")


def events(n):
    return [Event(f"e{i}", "truck-1", EventKind.REMOVED, "A", T0 + s(i)) for i in range(n)]


def count(conn):
    return conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def test_run_once_uploads_pending_and_marks_sent(env):
    client, conn, token, store = env
    store.add_events(events(3))
    res = Syncer(store, BASE, token, client).run_once()
    assert (res.reachable, res.sent) == (True, 3)
    assert store.pending() == [] and count(conn) == 3


def test_registry_pulled_into_store(env):
    client, conn, token, store = env
    Syncer(store, BASE, token, client).run_once()
    assert store.load_registry() == {"A": "Stihl saw"}


def test_unreachable_server_leaves_events_pending(env):
    _, _, token, store = env
    store.add_events(events(2))

    class Down:
        def get(self, *a, **k):
            raise ConnectionError("no route")
        post = get

    res = Syncer(store, BASE, token, Down()).run_once()
    assert (res.reachable, res.sent) == (False, 0)
    assert len(store.pending()) == 2


def test_failure_on_second_batch_keeps_it_pending_and_rerun_creates_no_duplicates(env):
    client, conn, token, store = env
    store.add_events(events(5))

    class FlakyAfterFirstPost:
        def __init__(self):
            self.posts = 0

        def get(self, *a, **k):
            return client.get(*a, **k)

        def post(self, *a, **k):
            self.posts += 1
            if self.posts == 2:
                raise ConnectionError("wifi dropped")
            return client.post(*a, **k)

    res = Syncer(store, BASE, token, FlakyAfterFirstPost(), batch=2).run_once()
    assert res.sent == 2 and len(store.pending()) == 3
    res = Syncer(store, BASE, token, client, batch=2).run_once()
    assert res.sent == 3 and store.pending() == [] and count(conn) == 5


def test_rejected_upload_stops_and_keeps_events(env):
    client, conn, _, store = env
    store.add_events(events(2))
    res = Syncer(store, BASE, "wrong-token", client).run_once()
    assert res.reachable is True and res.sent == 0 and len(store.pending()) == 2


def test_sync_hook_runs_at_most_every_60s(env):
    _, _, _, store = env
    calls = []

    class Counting:
        def run_once(self):
            calls.append(1)

    hook = sync_hook(Counting(), interval_s=60)
    for t in (0, 30, 59, 60, 61, 125):
        hook(T0 + s(t))
    assert len(calls) == 3


def test_rejected_batch_is_set_aside_and_later_events_still_upload(env):
    client, conn, token, store = env
    bad = Event("bad", "truck-9", EventKind.REMOVED, "A", T0)      # wrong unit -> 403
    store.add_events([bad] + events(2))
    res = Syncer(store, BASE, token, client, batch=1).run_once()
    assert res.sent == 2 and store.pending() == [] and store.failed_count() == 1
    assert count(conn) == 2


def test_sync_prunes_old_sent_events(env):
    client, conn, token, store = env
    store.add_events(events(5))
    Syncer(store, BASE, token, client, keep_sent=2).run_once()
    assert store.conn.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 2
