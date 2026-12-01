import sqlite3
import subprocess
from pathlib import Path

BACKUP = Path(__file__).parent.parent / "deploy" / "backup.sh"


def test_backup_script_makes_openable_copy_and_keeps_14(tmp_path):
    src = tmp_path / "server.db"
    with sqlite3.connect(src) as c:
        c.execute("CREATE TABLE t (x)")
        c.execute("INSERT INTO t VALUES (42)")
    out = tmp_path / "backups"
    for day in range(1, 17):
        subprocess.run(["bash", str(BACKUP), str(src), str(out), f"2026-12-{day:02d}"], check=True)
    files = sorted(p.name for p in out.iterdir())
    assert len(files) == 14
    assert files[0] == "server-2026-12-03.db" and files[-1] == "server-2026-12-16.db"
    with sqlite3.connect(out / files[-1]) as c:
        assert c.execute("SELECT x FROM t").fetchone()[0] == 42


def test_serve_factory_builds_app(tmp_path, monkeypatch):
    monkeypatch.setenv("TOOLTRACKER_DB", str(tmp_path / "s.db"))
    from tooltracker.server.serve import app
    assert app().title == "Tool Tracker"
