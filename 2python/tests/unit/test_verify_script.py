"""scripts/verify.py: the staff account is never written into a user-service this run did not start (review PR #12)."""
import importlib.util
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
