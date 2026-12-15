from datetime import datetime, timezone

import httpx
import pytest

from sequoia_common.auth import issue_token
from user_service.main import app

SECRET = "x" * 32
REGISTER = "mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token user { id email } } }"
LOGIN = REGISTER.replace("register", "login")


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("USER_DB_URL", f"sqlite+aiosqlite:///{(tmp_path / 'user.db').as_posix()}")
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            yield c


async def gql(c, query, variables=None, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return (await c.post("/graphql", json={"query": query, "variables": variables or {}}, headers=headers)).json()


async def test_register_login_me(client):
    made = (await gql(client, REGISTER, {"e": " A@Example.com ", "p": "longenough"}))["data"]["register"]
    assert made["user"]["email"] == "a@example.com"
    me = await gql(client, "{ me { id email } }", token=made["token"])
    assert me["data"]["me"] == made["user"]
    again = (await gql(client, LOGIN, {"e": "a@EXAMPLE.com", "p": "longenough"}))["data"]["login"]
    assert again["user"] == made["user"]


async def test_error_codes(client):
    async def code(q, e, p):
        return (await gql(client, q, {"e": e, "p": p}))["errors"][0]["extensions"]["code"]

    assert await code(REGISTER, "nope", "short") == "INVALID_EMAIL"
    assert await code(REGISTER, "a@b.co", "short") == "WEAK_PASSWORD"
    await gql(client, REGISTER, {"e": "a@b.co", "p": "longenough"})
    assert await code(REGISTER, "A@B.co", "longenough") == "EMAIL_TAKEN"
    assert await code(LOGIN, "a@b.co", "wrong-password") == "INVALID_CREDENTIALS"
    assert await code(LOGIN, "nobody@b.co", "longenough") == "INVALID_CREDENTIALS"


async def test_me_is_null_without_a_valid_token(client):
    assert (await gql(client, "{ me { id } }"))["data"]["me"] is None
    assert (await gql(client, "{ me { id } }", token="garbage"))["data"]["me"] is None


async def test_no_secret_no_start(tmp_path, monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        async with app.router.lifespan_context(app):
            pass


@pytest.mark.parametrize("path", ["/", "/users", "/docs", "/openapi.json", "/redoc"])
async def test_only_graphql_and_healthz(client, path):
    assert (await client.get(path)).status_code == 404


@pytest.mark.parametrize("sub", ["01", "9" * 50, "9223372036854775808", "abc", "99999"])
async def test_me_with_a_token_that_names_nobody_is_null(client, sub):
    token = issue_token(sub, SECRET, datetime.now(timezone.utc))
    assert await gql(client, "{ me { id } }", token=token) == {"data": {"me": None}}


async def test_business_error_is_one_info_line_without_arguments(client, caplog):
    caplog.set_level("INFO")
    body = await gql(client, LOGIN, {"e": "nobody@example.com", "p": "secret-password-1"})
    assert body["errors"][0]["extensions"]["code"] == "INVALID_CREDENTIALS"
    assert "business error INVALID_CREDENTIALS on login" in caplog.text
    assert "Traceback" not in caplog.text
    assert "nobody@example.com" not in caplog.text and "secret-password-1" not in caplog.text


async def test_unexpected_error_keeps_its_traceback(client, monkeypatch, caplog):
    from user_service import schema as user_schema

    def boom(*_):
        raise RuntimeError("boom")

    monkeypatch.setattr(user_schema.auth, "hash_password", boom)
    body = await gql(client, REGISTER, {"e": "a@example.com", "p": "longenough"})
    assert body["errors"]
    assert "Traceback" in caplog.text


# --- login rate limit: 10 attempts per email per 60 s, fake clock, in-process counters ---------------

@pytest.fixture
async def limited(client):
    """The client with a fake clock (ms) behind the login counters; returns (client, clock)."""
    from sequoia_common.ratelimit import InProcessCounterStore
    clock = [1_000_000]
    store = InProcessCounterStore(lambda: clock[0])
    app.state.login_store = store  # the lifespan already ran in `client`; swap the store it built
    return client, clock


async def code(c, email, password):
    body = await gql(c, LOGIN, {"e": email, "p": password})
    return body["errors"][0]["extensions"]["code"] if "errors" in body else None


async def test_eleventh_login_is_refused_even_with_the_right_password(limited):
    c, _ = limited
    await gql(c, REGISTER, {"e": "a@example.com", "p": "longenough"})
    for _ in range(10):
        assert await code(c, "a@example.com", "wrong password") == "INVALID_CREDENTIALS"
    assert await code(c, "a@example.com", "longenough") == "RATE_LIMITED"
    assert await code(c, "a@example.com", "wrong password") == "RATE_LIMITED"


async def test_the_longest_valid_email_is_still_limited_in_local_cache(client):
    """Review PR #2 finding 1: `login:` + a 254-character email is over local-cache's 256-character key limit."""
    from local_cache.main import create_app
    from sequoia_common.auth import normalize_email
    from sequoia_common.ratelimit import LocalCacheCounterStore
    cache = httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(lambda: 1_000_000)), timeout=1.0)
    app.state.login_store = LocalCacheCounterStore("http://local-cache", cache)
    email = "a" * 64 + "@" + ".".join(["b" * 60] * 2) + "." + "c" * 59 + ".example"
    assert len(email) == 254 and normalize_email(email) == email
    codes = [await code(client, email, "wrong password") for _ in range(11)]
    assert codes == ["INVALID_CREDENTIALS"] * 10 + ["RATE_LIMITED"]


async def test_login_recovers_after_60_seconds(limited):
    c, clock = limited
    await gql(c, REGISTER, {"e": "a@example.com", "p": "longenough"})
    for _ in range(10):
        await code(c, "a@example.com", "wrong password")
    assert await code(c, "a@example.com", "longenough") == "RATE_LIMITED"
    clock[0] += 60_000
    assert await code(c, "a@example.com", "longenough") is None


async def test_refused_attempts_are_not_counted(limited):
    c, clock = limited
    for _ in range(10):
        await code(c, "a@example.com", "wrong password")
    clock[0] += 30_000
    for _ in range(5):  # refused: must not extend the block
        assert await code(c, "a@example.com", "wrong password") == "RATE_LIMITED"
    clock[0] += 30_000  # the first 10 are now 60 s old
    assert await code(c, "a@example.com", "wrong password") == "INVALID_CREDENTIALS"


async def test_other_emails_and_other_spellings(limited):
    c, _ = limited
    for _ in range(10):
        await code(c, "a@example.com", "wrong password")
    assert await code(c, "b@example.com", "wrong password") == "INVALID_CREDENTIALS"
    assert await code(c, "  A@EXAMPLE.com ", "wrong password") == "RATE_LIMITED"


async def test_an_invalid_email_is_never_limited(limited):
    c, _ = limited
    for _ in range(15):
        assert await code(c, "not an email", "wrong password") == "INVALID_CREDENTIALS"


@pytest.mark.parametrize("email", ["k@example.com".replace("k", "\u212a"), "j\u00e9@example.com", "\u4f60@example.com"])
async def test_an_email_that_cannot_be_normalised_is_refused_without_hashing(limited, monkeypatch, email):
    from sequoia_common import auth
    calls = []
    monkeypatch.setattr(auth, "verify_password", lambda *a: calls.append(a) or False)
    c, _ = limited
    assert await code(c, email, "wrong password") == "INVALID_CREDENTIALS"
    assert calls == []


async def test_aliased_logins_in_one_request_count_one_by_one(limited):
    c, _ = limited
    await gql(c, REGISTER, {"e": "a@example.com", "p": "longenough"})
    q = "mutation { " + " ".join(f'a{i}: login(email: "a@example.com", password: "longenough") {{ token }}' for i in range(12)) + " }"
    body = await gql(c, q)  # the mutation fields run in order and stop at the first error
    assert [e["extensions"]["code"] for e in body["errors"]] == ["RATE_LIMITED"]
    assert body["errors"][0]["path"] == ["a10"]
    assert await code(c, "a@example.com", "longenough") == "RATE_LIMITED"


async def test_the_email_never_reaches_the_logs(limited, caplog):
    c, _ = limited
    caplog.set_level("INFO")  # DEBUG would show aiosqlite's bound SQL parameters, which is not our code
    for _ in range(12):
        await code(c, "secret.person@example.com", "wrong password")
    assert "RATE_LIMITED" in caplog.text
    assert "secret.person" not in caplog.text


async def test_the_default_policy_file_is_shared_and_has_login():
    from sequoia_common.ratelimit import DEFAULT_POLICY_FILE, load_policy_file
    assert load_policy_file(DEFAULT_POLICY_FILE)["login"].sustained_limit == 10
