"""scripts/dev.py must refuse a port that something else already answers on (P1 retro) and stop its children on SIGTERM (P3-10)."""
import http.server
import importlib.util
import os
import pathlib
import signal
import socket
import subprocess
import sys
import threading
import time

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


@pytest.mark.skipif(os.name == "nt", reason="POSIX signals")
def test_sigterm_stops_the_children_like_ctrl_c(tmp_path):
    """P3-10: `kill <dev.py pid>` must run stop_all(), not leave the services running."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    pid_file = tmp_path / "child.pid"
    child = (f"import os, http.server; open({str(pid_file)!r}, 'w').write(str(os.getpid())); "
             f"http.server.ThreadingHTTPServer(('127.0.0.1', {port}), http.server.SimpleHTTPRequestHandler).serve_forever()")
    runner = (
        "import importlib.util, sys\n"
        f"sys.path.insert(0, {str(SCRIPTS)!r})\n"
        f"spec = importlib.util.spec_from_file_location('dev', {str(SCRIPTS / 'dev.py')!r})\n"
        "dev = importlib.util.module_from_spec(spec); spec.loader.exec_module(dev)\n"
        f"svc = {{'name': 'fake', 'url': 'http://127.0.0.1:{port}/', 'cmd': [sys.executable, '-c', {child!r}],"
        f" 'cwd': {str(tmp_path)!r}, 'env': {{}}}}\n"
        "dev._services = lambda stack: [svc]\n"
        "dev.gen_proto.generate = lambda: None\n"
        "dev.main()\n"
    )
    proc = subprocess.Popen([sys.executable, "-c", runner], stdout=subprocess.PIPE, text=True,
                            env={**os.environ, "PYTHONUNBUFFERED": "1"})
    try:
        for line in proc.stdout:
            if line.strip() == "ready":
                break
        child_pid = int(pid_file.read_text())
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=15)
        deadline = time.time() + 5
        while _alive(child_pid) and time.time() < deadline:
            time.sleep(0.1)
        assert not _alive(child_pid)
        with socket.socket() as s:
            assert s.connect_ex(("127.0.0.1", port)) != 0
    finally:
        proc.kill()
        if pid_file.exists() and _alive(int(pid_file.read_text())):
            os.kill(int(pid_file.read_text()), signal.SIGKILL)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True
