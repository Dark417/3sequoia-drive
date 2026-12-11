"""East-west gRPC API of fleet-service (contracts/proto/fleet/v1/fleet.proto). Status codes follow the proto header."""
import grpc
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fleet_service import holds
from fleet_service.models import Vehicle
from sequoia_common.ids import parse_id
from sequoia_common.scalars import parse_datetime
from sequoia_proto.fleet.v1 import fleet_pb2, fleet_pb2_grpc


def _vehicle_id(value: str) -> int:
    number = parse_id(value)
    if number is None:
        raise ValueError(f"malformed vehicle_id {value!r}")
    return number


class FleetServicer(fleet_pb2_grpc.FleetServiceServicer):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    async def GetVehicle(self, request, context):
        try:
            vehicle_id = _vehicle_id(request.vehicle_id)
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        async with self._sf() as session:
            vehicle = await session.get(Vehicle, vehicle_id)
        if vehicle is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, f"vehicle {request.vehicle_id} not found")
        return fleet_pb2.GetVehicleResponse(vehicle_id=str(vehicle.id), daily_rate_cents=vehicle.daily_rate_cents)

    async def CreateHold(self, request, context):
        try:
            vehicle_id = _vehicle_id(request.vehicle_id)
            start_at = parse_datetime(request.start_at)
            end_at = parse_datetime(request.end_at)
            if not request.reservation_id:
                raise ValueError("reservation_id is required")
            if end_at <= start_at:
                raise ValueError("end_at must be after start_at")
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        try:
            await holds.create_hold(self._sf, vehicle_id, start_at, end_at, request.reservation_id)
        except holds.VehicleNotFoundError:
            await context.abort(grpc.StatusCode.NOT_FOUND, f"vehicle {request.vehicle_id} not found")
        except holds.HoldOverlapError as e:
            await context.abort(grpc.StatusCode.ALREADY_EXISTS, str(e))
        return fleet_pb2.CreateHoldResponse()

    async def ReleaseHold(self, request, context):
        await holds.release_hold(self._sf, request.reservation_id)
        return fleet_pb2.ReleaseHoldResponse()


async def start_grpc_server(session_factory: async_sessionmaker[AsyncSession], port: int = 0) -> tuple[grpc.aio.Server, int]:
    """Start serving on 127.0.0.1 and ::1 (port 0 = pick a free one). Returns the server and the port.

    Python/FastAPI-specific: bind both loopback addresses explicitly, because on Windows `localhost`
    resolves to ::1 first and grpc's own "localhost" bind is not guaranteed to cover both.
    """
    server = grpc.aio.server()
    fleet_pb2_grpc.add_FleetServiceServicer_to_server(FleetServicer(session_factory), server)
    port = server.add_insecure_port(f"127.0.0.1:{port}")
    if port == 0:
        raise RuntimeError("could not bind the gRPC port on 127.0.0.1")
    try:
        server.add_insecure_port(f"[::1]:{port}")
    except RuntimeError:
        pass  # no IPv6 loopback on this host; then clients cannot resolve localhost to it either
    await server.start()
    return server, port
