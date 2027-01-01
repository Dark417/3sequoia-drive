"""scripts/dev.py must refuse a port that something else already answers on (P1 retro)."""
import http.server
import importlib.util
import pathlib
import sys
import threading

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[3] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("dev", SCRIPTS / "dev.py")
dev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dev)


class _Ok(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def stale(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Ok)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    svc = {"name": "fleet-service", "url": f"http://127.0.0.1:{server.server_port}/healthz",
           "cmd": [sys.executable, "-c", "raise SystemExit('must not be started')"], "cwd": str(SCRIPTS), "env": {}}
    monkeypatch.setattr(dev, "_services", lambda stack: [svc])
    monkeypatch.setattr(dev.gen_proto, "generate", lambda: None)
    yield svc
    server.shutdown()
    server.server_close()


def test_a_taken_port_stops_the_start(stale, monkeypatch, capsys):
    monkeypatch.delenv("SEQUOIA_REUSE", raising=False)
    with pytest.raises(SystemExit) as stop:
        with dev.start_stack("python"):
            pass
    assert stop.value.code == 1
    out = capsys.readouterr().out
    assert "already answers" in out and "SEQUOIA_REUSE=1" in out


def test_reuse_is_opt_in(stale, monkeypatch, capsys):
    monkeypatch.setenv("SEQUOIA_REUSE", "1")
    with dev.start_stack("python"):
        pass
    assert "reusing it" in capsys.readouterr().out


def test_dev_with_postgres_keeps_its_databases_and_creates_only_the_missing_ones(monkeypatch):
    statements = []

    def admin(_url, statement, *args):
        statements.append(statement)
        return args and args[0] == "sequoia_dev_user"  # this one is there already

    monkeypatch.setattr(dev.databases, "admin", admin)
    monkeypatch.setattr(dev.databases.migrate, "migrate", lambda service, url: None)
    monkeypatch.setenv("DB", "postgres")
    monkeypatch.setenv("PG_URL", "postgresql://u:pw@localhost:5432/postgres")
    with dev.dev_databases("python"):
        assert dev.os.environ["FLEET_DB_URL"] == "postgresql+asyncpg://u:pw@localhost:5432/sequoia_dev_fleet"
    assert [s.split('"')[1] for s in statements if s.startswith("CREATE")] == [f"sequoia_dev_{s}" for s in ("fleet", "booking", "payment")]
    assert not [s for s in statements if s.startswith("DROP")]


def test_a_printed_log_shows_no_password():
    text = dev._hide_passwords("jdbc:postgresql://h/x?user=u&password=s3cret, postgresql+asyncpg://u:s3cret@h/x")
    assert "s3cret" not in text and "@h/x" in text


def test_a_probe_reads_and_writes_a_sqlite_file_through_one_helper(tmp_path):
    sys.path.insert(0, str(SCRIPTS / "probes"))
    import stored

    url = f"sqlite+aiosqlite:///{(tmp_path / 'x.db').as_posix()}"
    (tmp_path / "x.db").touch()
    stored.execute(url, "CREATE TABLE t (id TEXT, created_at TEXT)")
    stored.execute(url, "INSERT INTO t VALUES (?, ?)", ("a", "2030-01-01 10:00:00.000000"))
    stored.an_hour_older(url, "t")
    assert stored.rows(url, "SELECT * FROM t WHERE id = ?", ("a",)) == [{"id": "a", "created_at": "2030-01-01 09:00:00.000000"}]
    assert stored.numbered("a = ? AND b = ?") == "a = $1 AND b = $2"
