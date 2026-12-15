"""scripts/verify.py: the staff account is never written into a user-service this run did not start; the grace period (review PR #12)."""
import importlib.util
import io
import pathlib
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[3] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("verify", SCRIPTS / "verify.py")
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


def test_seed_staff_leaves_a_reused_user_service_alone(monkeypatch):
    asked = []
    monkeypatch.setattr(verify.urllib.request, "urlopen", lambda *a, **k: asked.append(a))
    stack = verify.Stack([{"name": "user-service"}])  # started nothing: user-service is reused
    with pytest.raises(SystemExit) as stop:
        verify.seed_staff(stack)
    assert "user-service" in str(stop.value) and "SEQUOIA_REUSE" in str(stop.value)
    assert asked == [], "nothing is registered in its database"


def test_the_tested_services_get_the_default_grace_period(monkeypatch):
    monkeypatch.setenv("NO_SHOW_GRACE_HOURS", "0")
    monkeypatch.setattr(verify, "logic", lambda: None)
    monkeypatch.setattr(verify.gen_proto, "generate", lambda: None)
    seen = []

    def start(_stack):
        seen.append(verify.os.environ["NO_SHOW_GRACE_HOURS"])
        raise SystemExit

    monkeypatch.setattr(verify, "start_stack", start)
    with pytest.raises(SystemExit):
        verify.main(["phase", "P5"])
    assert seen == ["24"]


def test_seed_staff_restarts_user_service_in_local_mode(monkeypatch):
    class OwnStack:
        started = []
        owns = stop = staticmethod(lambda _name: True)

        def start(self, name, env):
            self.started.append((name, env))

    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("SEED_STAFF_EMAIL", "")
    monkeypatch.setattr(verify.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b'{"data": {}}'))
    stack = OwnStack()
    verify.seed_staff(stack)
    assert stack.started == [("user-service", {"APP_ENV": "local"})]
