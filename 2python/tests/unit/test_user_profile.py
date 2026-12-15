"""P5-F2-T1: profile rules and visibility, SEED_STAFF_EMAIL, columns added to an older database."""
import sqlite3
from datetime import datetime, timezone

import httpx
import pytest

from sequoia_common.auth import issue_token, verify_identity
from user_service import profile
from user_service.main import app

SECRET = "x" * 32
REGISTER = "mutation($e: String!) { register(email: $e, password: \"longenough\") { token user { id profile { phone } } } }"
LOGIN = REGISTER.replace("register", "login")
UPDATE = "mutation($i: ProfileInput!) { updateProfile(input: $i) { id profile { fullName phone licenseNumber licenseExpiresOn } } }"
JANE = {"fullName": "Jane", "phone": "555", "licenseNumber": "TX-1", "licenseExpiresOn": "2031-02-28"}


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "user.db"
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("USER_DB_URL", f"sqlite+aiosqlite:///{path.as_posix()}")
    monkeypatch.delenv("SEED_STAFF_EMAIL", raising=False)
    monkeypatch.setenv("APP_ENV", "local")
    return path


async def ask(*requests):
    """Start the service once and send (query, variables, token) requests; the answers."""
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            return [(await c.post("/graphql", json={"query": q, "variables": v},
                                  headers={"Authorization": f"Bearer {t}"} if t else {})).json() for q, v, t in requests]


def role_of(token: str) -> str:
    return verify_identity(token, SECRET, datetime.now(timezone.utc)).role


def test_text_is_trimmed_of_spaces_only_and_counted_in_code_points():
    assert profile.clean_text("  a b ", 10) == "a b"
    assert profile.clean_text("\U0001f600" * 5, 5) == "\U0001f600" * 5
    assert profile.clean_text(" a", 5) == " a"  # a no-break space is kept: both stacks trim U+0020 only
    for bad in ("", "   ", "abcdef", "a\tb", "a\x7f", "a\x85", "a\ud800"):
        with pytest.raises(ValueError):
            profile.clean_text(bad, 5)


def test_dates_are_exactly_iso_and_real():
    assert profile.parse_date("2032-02-29").isoformat() == "2032-02-29"
    assert profile.parse_date("1900-01-01") and profile.parse_date("9999-12-31")
    for bad in ("", "2031-02-29", "20310201", "2031-2-1", "2031-W05-1", "1899-12-31", "0000-01-01", " 2031-02-01", "2031-02-01\n", "٢٠٣١-02-01"):
        with pytest.raises(ValueError):
            profile.parse_date(bad)


async def test_login_shows_the_own_profile_and_a_bad_role_is_nobody(db):
    [made] = await ask((REGISTER, {"e": "a@example.com"}, None))
    token, uid = made["data"]["register"]["token"], made["data"]["register"]["user"]["id"]
    forged_role = issue_token(uid, SECRET, datetime.now(timezone.utc), "OWNER")
    gone = issue_token("999", SECRET, datetime.now(timezone.utc))
    saved, again, nobody, no_account = await ask(
        (UPDATE, {"i": JANE}, token), (LOGIN, {"e": "a@example.com"}, None), ("{ me { id } }", {}, forged_role), (UPDATE, {"i": JANE}, gone))
    assert saved["data"]["updateProfile"] == {"id": uid, "profile": JANE}
    assert again["data"]["login"]["user"]["profile"] == {"phone": "555"}
    assert nobody["data"]["me"] is None
    assert no_account["errors"][0]["extensions"]["code"] == "UNAUTHENTICATED"


@pytest.mark.parametrize("app_env, expected", [("local", "STAFF"), ("dev", "CUSTOMER"), (None, "CUSTOMER")])
async def test_seed_staff_promotes_a_registered_account_in_local_only(db, monkeypatch, app_env, expected):
    [made] = await ask((REGISTER, {"e": "boss@example.com"}, None))
    assert role_of(made["data"]["register"]["token"]) == "CUSTOMER"
    monkeypatch.setenv("SEED_STAFF_EMAIL", " Boss@Example.com ")
    monkeypatch.setenv("APP_ENV", app_env) if app_env else monkeypatch.delenv("APP_ENV")
    [again] = await ask((LOGIN, {"e": "boss@example.com"}, None))
    assert role_of(again["data"]["login"]["token"]) == expected


async def test_seed_staff_creates_nobody_and_keeps_an_admin(db, monkeypatch, caplog):
    caplog.set_level("INFO")
    monkeypatch.setenv("SEED_STAFF_EMAIL", "boss@example.com")
    [made] = await ask((REGISTER, {"e": "boss@example.com"}, None))
    assert role_of(made["data"]["register"]["token"]) == "CUSTOMER" and "no such account yet" in caplog.text
    with sqlite3.connect(db) as c:
        c.execute("UPDATE users SET role = 'ADMIN'")
    old_token = made["data"]["register"]["token"]
    again, me = await ask((LOGIN, {"e": "boss@example.com"}, None), ("{ me { role } }", {}, old_token))
    assert role_of(again["data"]["login"]["token"]) == "ADMIN"
    assert me["data"]["me"] == {"role": "ADMIN"}, "the stored role, also while the token still says CUSTOMER"


@pytest.mark.parametrize("app_env, expected", [("local", "ADMIN"), ("dev", "CUSTOMER")])
async def test_seed_admin_promotes_a_customer_and_a_staff_account(db, monkeypatch, app_env, expected):
    """P6, card D6. The same address in both variables ends as ADMIN, also after another restart."""
    made, staff = await ask((REGISTER, {"e": "boss@example.com"}, None), (REGISTER, {"e": "desk@example.com"}, None))
    assert role_of(made["data"]["register"]["token"]) == "CUSTOMER"
    with sqlite3.connect(db) as c:
        c.execute("UPDATE users SET role = 'STAFF' WHERE email = 'desk@example.com'")
    monkeypatch.setenv("APP_ENV", app_env)
    monkeypatch.setenv("SEED_STAFF_EMAIL", "boss@example.com")
    monkeypatch.setenv("SEED_ADMIN_EMAIL", " Boss@Example.com ")
    for _ in range(2):
        [again] = await ask((LOGIN, {"e": "boss@example.com"}, None))
        assert role_of(again["data"]["login"]["token"]) == expected
    monkeypatch.setenv("SEED_ADMIN_EMAIL", "desk@example.com")
    [desk] = await ask((LOGIN, {"e": "desk@example.com"}, None))
    assert role_of(desk["data"]["login"]["token"]) == ("ADMIN" if app_env == "local" else "STAFF")


async def test_a_database_from_before_p5_gets_the_columns_and_keeps_its_rows(db):
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE users (id INTEGER NOT NULL, email VARCHAR NOT NULL, password_hash VARCHAR NOT NULL, "
                  "created_at DATETIME NOT NULL, PRIMARY KEY (id), UNIQUE (email))")
        c.execute("INSERT INTO users VALUES (1, 'old@example.com', 'x', '2026-01-01 00:00:00.000000')")
    token = issue_token("1", SECRET, datetime.now(timezone.utc))
    me, saved = await ask(("{ me { email profile { phone } } }", {}, token), (UPDATE, {"i": JANE}, token))
    assert me["data"]["me"] == {"email": "old@example.com", "profile": None}
    assert saved["data"]["updateProfile"]["profile"] == JANE
    await ask()  # a second start changes nothing
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT role, license_expires_on FROM users").fetchall() == [("CUSTOMER", "2031-02-28")]
