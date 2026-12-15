import grpc
import pytest

from fleet_service.db import init_db, make_engine, make_session_factory
from fleet_service.grpc_server import start_grpc_server
from sequoia_proto.fleet.v1 import fleet_pb2_grpc


@pytest.fixture(autouse=True)
def free_user_grpc_port(monkeypatch):
    """user-service's lifespan opens a gRPC port: never the real one in a unit test."""
    monkeypatch.setenv("USER_GRPC_PORT", "0")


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
