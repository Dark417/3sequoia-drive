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
