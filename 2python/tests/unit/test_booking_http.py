import asyncio
from datetime import datetime, timezone

import httpx
import pytest

from booking_service import main
from booking_service.main import app
from sequoia_common.auth import issue_token

SECRET = "b" * 32
LIST = {"query": "{ reservations { id } }"}


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("BOOKING_DB_URL", f"sqlite+aiosqlite:///{(tmp_path / 'booking.db').as_posix()}")
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            yield c


async def test_healthz(client):
    r = await client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


async def test_a_stop_waits_for_the_jobs_and_cancels_none(tmp_path, monkeypatch):
    """Self-check P7, finding 3: a database connection cancelled while it closes can keep the process for ever."""
    ended = []

    def job(name, seconds):
        async def run(*args):
            stop = args[-1]
            await stop.wait()
            await asyncio.sleep(seconds)  # the round it is in
            ended.append(name)
        return run

    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("BOOKING_DB_URL", f"sqlite+aiosqlite:///{(tmp_path / 'booking.db').as_posix()}")
    monkeypatch.setattr(main, "run_every_minute", job("no-shows", 5.5))  # a round takes up to about 8 s; it was cut off after 5
    monkeypatch.setattr(main, "run_every_hour", job("orphans", 0))
    monkeypatch.setattr(main.pending, "run_every_minute", job("pending", 0.1))
    async with app.router.lifespan_context(app):
        pass
    assert ended == ["orphans", "pending", "no-shows"]


@pytest.mark.parametrize("path", ["/", "/reservations", "/quote", "/docs", "/openapi.json", "/redoc"])
async def test_only_graphql_and_healthz(client, path):
    assert (await client.get(path)).status_code == 404


async def test_no_secret_no_start(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        async with app.router.lifespan_context(app):
            pass


def _code(body: dict) -> str | None:
    return (body["errors"][0].get("extensions") or {}).get("code") if body.get("errors") else None


async def test_identity_comes_from_the_authorization_header(client):
    now = datetime.now(timezone.utc)
    good = issue_token("7", SECRET, now)
    ok = (await client.post("/graphql", json=LIST, headers={"Authorization": f"Bearer {good}"})).json()
    assert ok == {"data": {"reservations": []}}
    for headers in ({}, {"Authorization": good}, {"Authorization": f"Bearer {issue_token('7', 'c' * 32, now)}"}):
        assert _code((await client.post("/graphql", json=LIST, headers=headers)).json()) == "UNAUTHENTICATED", headers


async def test_token_with_a_non_canonical_sub_means_nobody_is_signed_in(client):
    now = datetime.now(timezone.utc)
    for sub in ("01", "9" * 50, "abc"):
        headers = {"Authorization": f"Bearer {issue_token(sub, SECRET, now)}"}
        assert _code((await client.post("/graphql", json=LIST, headers=headers)).json()) == "UNAUTHENTICATED", sub
