"""booking's view of fleet-service's gRPC API: status codes become exceptions (Design Doc 4.6)."""
from datetime import datetime

import grpc

from sequoia_common.ids import is_unicode
from sequoia_common.scalars import format_datetime
from sequoia_proto.fleet.v1 import fleet_pb2, fleet_pb2_grpc

TIMEOUT_SECONDS = 10


class VehicleNotFoundError(Exception):
    pass


class VehicleUnavailableError(Exception):
    """Another hold overlaps the window."""


class HoldNotAllowedError(VehicleUnavailableError):
    """P6: the vehicle is retired, or cannot take the place of the one held now."""


class FleetError(Exception):
    """fleet is unreachable or answered unexpectedly. Never a business answer such as 'unavailable'."""


class FleetUnreachableError(FleetError):
    """Only gRPC UNAVAILABLE and DEADLINE_EXCEEDED: the call did not get an answer."""


def _failure(call: str, e: grpc.aio.AioRpcError) -> FleetError:
    text = f"{call} failed: {e.code().name}"
    if e.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
        return FleetUnreachableError(text)
    return FleetError(text)


class FleetClient:
    def __init__(self, channel: grpc.aio.Channel):
        self._stub = fleet_pb2_grpc.FleetServiceStub(channel)

    async def get_daily_rate(self, vehicle_id: str, timeout: float = TIMEOUT_SECONDS) -> int:
        if not is_unicode(vehicle_id):  # protobuf cannot encode it
            raise VehicleNotFoundError(vehicle_id)
        try:
            reply = await self._stub.GetVehicle(fleet_pb2.GetVehicleRequest(vehicle_id=vehicle_id), timeout=timeout)
        except grpc.aio.AioRpcError as e:
            # INVALID_ARGUMENT here means a malformed id ("abc", ""): no such vehicle either.
            if e.code() in (grpc.StatusCode.NOT_FOUND, grpc.StatusCode.INVALID_ARGUMENT):
                raise VehicleNotFoundError(vehicle_id) from e
            raise _failure("GetVehicle", e) from e
        return reply.daily_rate_cents

    async def create_hold(self, vehicle_id: str, start_at: datetime, end_at: datetime, reservation_id: str,
                          timeout: float = TIMEOUT_SECONDS, *, confirmation_code: str = "", replaces: str = "") -> None:
        request = fleet_pb2.CreateHoldRequest(
            vehicle_id=vehicle_id, start_at=format_datetime(start_at), end_at=format_datetime(end_at),
            reservation_id=reservation_id, confirmation_code=confirmation_code, replaces=replaces,
        )
        try:
            await self._stub.CreateHold(request, timeout=timeout)
        except grpc.aio.AioRpcError as e:
            if e.code() == grpc.StatusCode.ALREADY_EXISTS:
                raise VehicleUnavailableError(vehicle_id) from e
            if e.code() == grpc.StatusCode.FAILED_PRECONDITION:
                raise HoldNotAllowedError(vehicle_id) from e
            if e.code() == grpc.StatusCode.NOT_FOUND:
                raise VehicleNotFoundError(vehicle_id) from e
            raise _failure("CreateHold", e) from e

    async def release_hold(self, reservation_id: str, timeout: float = TIMEOUT_SECONDS) -> None:
        try:
            await self._stub.ReleaseHold(fleet_pb2.ReleaseHoldRequest(reservation_id=reservation_id), timeout=timeout)
        except grpc.aio.AioRpcError as e:
            raise _failure("ReleaseHold", e) from e
