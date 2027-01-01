import grpc
import pytest

from booking_service.payment_client import PaymentClient
from fleet_service.db import init_db, make_engine, make_session_factory
from fleet_service.grpc_server import start_grpc_server
from payment_service import db as payment_db
from payment_service import grpc_server as payment_grpc
from sequoia_proto.fleet.v1 import fleet_pb2_grpc


@pytest.fixture(autouse=True)
def free_user_grpc_port(monkeypatch):
    """user-service's lifespan opens a gRPC port: never the real one in a unit test."""
    monkeypatch.setenv("USER_GRPC_PORT", "0")


@pytest.fixture(autouse=True)
def no_redis(monkeypatch):
    """Unit tests need no server: a REDIS_URL in the shell would send user-service's login count to Redis."""
    monkeypatch.delenv("REDIS_URL", raising=False)


@pytest.fixture
async def fleet_channel(tmp_path):
    """A real fleet gRPC server on a free port with its own seeded database, and a channel to it."""
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'fleet.db').as_posix()}")
    await init_db(engine)
    server, port = await start_grpc_server(make_session_factory(engine), 0)
    # "localhost" resolves to ::1 first on Windows; this checks both loopbacks are served.
    async with grpc.aio.insecure_channel(f"localhost:{port}") as channel:
        yield channel
    await server.stop(None)
    await engine.dispose()


@pytest.fixture
def stub(fleet_channel):
    return fleet_pb2_grpc.FleetServiceStub(fleet_channel)


@pytest.fixture
async def payments(tmp_path):
    """A client of a real payment-service with a ledger of its own; the card TEST_TIMEOUT takes 1 s."""
    engine = payment_db.make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'payment.db').as_posix()}")
    await payment_db.init_db(engine)
    server, port = await payment_grpc.start_grpc_server(payment_db.make_session_factory(engine), 0, timeout_card_seconds=1)
    async with grpc.aio.insecure_channel(f"localhost:{port}") as channel:
        yield PaymentClient(channel)
    await server.stop(None)
    await engine.dispose()
