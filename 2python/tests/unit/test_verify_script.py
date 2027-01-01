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
    monkeypatch.delenv("DB", raising=False)  # this test also runs inside `DB=postgres verify.py`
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


databases = verify.databases


def test_postgres_urls_name_the_database_in_the_path():
    pg = "postgresql://sequoia:p%40+w@db:5433/postgres"
    assert databases.service_url("python", pg, "x") == "postgresql+asyncpg://sequoia:p%40+w@db:5433/x"
    assert databases.service_url("java", pg, "x") == "jdbc:postgresql://db:5433/x?user=sequoia&password=p%40%2Bw"


def test_an_unknown_db_is_a_usage_error(monkeypatch):
    monkeypatch.setenv("DB", "mysql")
    with pytest.raises(SystemExit, match="usage"):
        databases.postgres_wanted()


def _fake_server(monkeypatch, existing=()):
    statements = []

    def admin(_url, statement, *args):
        statements.append(statement)
        return args and args[0] in existing

    monkeypatch.setattr(databases, "admin", admin)
    monkeypatch.setattr(databases.migrate, "migrate", lambda service, url: None)
    monkeypatch.setenv("PG_URL", "postgresql://u:pw@localhost:5432/postgres")
    for name in ("USER_DB_URL", "GATEWAY_RL_STORE", "REDIS_URL"):
        monkeypatch.delenv(name, raising=False)
    return statements


def test_a_run_drops_the_databases_it_created_and_no_other_also_when_it_fails(monkeypatch, capsys):
    statements = _fake_server(monkeypatch)
    monkeypatch.setenv("DB", "postgres")
    with pytest.raises(RuntimeError), verify.fresh_databases("python"):
        assert verify.os.environ["GATEWAY_RL_STORE"] == "redis"
        assert verify.os.environ["REDIS_URL"] == databases.DEFAULT_REDIS_URL
        assert verify.os.environ["USER_DB_URL"].endswith("_user")
        raise RuntimeError
    created = [s.split('"')[1] for s in statements if s.startswith("CREATE")]
    run = created[0].split("_")[1]
    assert len(run) == 8 and created == [f"sequoia_{run}_{s}" for s in ("user", "fleet", "booking", "payment")]
    assert [s.split('"')[1] for s in statements if s.startswith("DROP")] == created
    assert "USER_DB_URL" not in verify.os.environ and "pw" not in capsys.readouterr().out


@pytest.mark.parametrize("db, runs_p8", [("sqlite", False), ("postgres", True)])
def test_acceptance_p8_and_the_database_tests_run_only_with_postgres(monkeypatch, capsys, db, runs_p8):
    ran = []
    monkeypatch.setenv("DB", db)
    monkeypatch.setenv("PG_URL", "postgresql://u:pw@localhost:5432/postgres")
    monkeypatch.setenv("NO_SHOW_GRACE_HOURS", "24")
    monkeypatch.setattr(verify, "JAVA", False)
    monkeypatch.setattr(verify, "logic", lambda: None)
    monkeypatch.setattr(verify.gen_proto, "generate", lambda: None)
    monkeypatch.setattr(verify, "fresh_databases", verify.contextlib.nullcontext)
    monkeypatch.setattr(verify, "start_stack", lambda _stack: verify.contextlib.nullcontext())
    monkeypatch.setattr(verify, "seed_staff", lambda _stack: None)
    monkeypatch.setattr(verify, "seed_admin", lambda _stack: None)
    monkeypatch.setattr(verify, "pytest", lambda _name, path: ran.append(path))
    monkeypatch.setattr(verify.failover, "check_owned", lambda _stack: [])
    monkeypatch.setattr(verify.failover, "run", lambda _stack: [])
    monkeypatch.setattr(verify.xff_spoof, "run", lambda _stack: [])
    verify.main(["phase", "P8", "--api-only"])
    assert ("tests/acceptance/P8" in ran) is runs_p8 and ("2python/tests/db" in ran) is runs_p8
    assert "tests/acceptance/P7" in ran
    assert ("needs DB=postgres: not run" in capsys.readouterr().out) is not runs_p8


def test_a_rate_limit_store_already_chosen_is_kept(monkeypatch):
    monkeypatch.setattr(databases, "admin", lambda *a: None)
    monkeypatch.setattr(databases.migrate, "migrate", lambda service, url: None)
    monkeypatch.setenv("PG_URL", "postgresql://sequoia:x@db:5433/postgres")
    monkeypatch.setenv("GATEWAY_RL_STORE", "local_cache")
    with verify.fresh_databases("python"):
        assert verify.os.environ["GATEWAY_RL_STORE"] == "local_cache"
    assert verify.os.environ["GATEWAY_RL_STORE"] == "local_cache"
