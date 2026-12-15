"""P5-F2-T2: user-service's gRPC answers as booking's client reads them."""
from datetime import date, datetime, timezone

import grpc
import pytest

from booking_service.user_client import Customer, UserClient, UserServiceUnreachableError
from user_service.db import init_db, make_engine, make_session_factory
from user_service.grpc_server import start_grpc_server
from user_service.models import User


@pytest.fixture
async def client(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'user.db').as_posix()}")
    await init_db(engine)
    sessions = make_session_factory(engine)
    async with sessions() as s:
        now = datetime.now(timezone.utc)
        s.add(User(email="a@example.com", password_hash="x", created_at=now, license_expires_on=date(2031, 2, 28)))
        s.add(User(email="b@example.com", password_hash="x", created_at=now))
        await s.commit()
    server, port = await start_grpc_server(sessions)
    async with grpc.aio.insecure_channel(f"localhost:{port}") as channel:
        yield UserClient(channel)
    await server.stop(None)
    await engine.dispose()


async def test_get_customer(client):
    assert await client.get_customer("1") == Customer("1", date(2031, 2, 28))
    assert await client.get_customer("2") == Customer("2", None)
    for nobody in ("3", "", "01", "abc", "9" * 50):
        assert await client.get_customer(nobody) is None, nobody


async def test_find_by_email_normalizes_as_login_does(client):
    assert (await client.find_by_email("  A@Example.COM ")).id == "1"
    for nobody in ("c@example.com", "", "not an email"):
        assert await client.find_by_email(nobody) is None, nobody


async def test_an_email_that_is_not_valid_unicode_is_nobody(client):
    assert await client.find_by_email("a\ud800@example.com") is None  # protobuf cannot encode a lone surrogate


async def test_no_server_is_unreachable_not_unknown():
    async with grpc.aio.insecure_channel("localhost:1") as channel:
        with pytest.raises(UserServiceUnreachableError):
            await UserClient(channel).get_customer("1")
