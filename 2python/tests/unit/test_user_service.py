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
