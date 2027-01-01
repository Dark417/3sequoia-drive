"""East-west gRPC API of fleet-service (contracts/proto/fleet/v1/fleet.proto). Status codes follow the proto header."""
import grpc
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fleet_service import holds
from fleet_service.models import Location, Vehicle
from fleet_service.rates import daily_rate
from sequoia_common.grpc_loopback import start_on_loopback
from sequoia_common.ids import parse_id
from sequoia_common.scalars import parse_datetime
from sequoia_proto.fleet.v1 import fleet_pb2, fleet_pb2_grpc


def _vehicle_id(value: str) -> int:
    number = parse_id(value)
    if number is None:
        raise ValueError(f"malformed vehicle_id {value!r}")
    return number


def _location_id(value: str) -> int:
    number = parse_id(value)
    if number is None:
        raise ValueError(f"malformed location_id {value!r}")
    return number


def _optional_location(value: str) -> int | None:
    return _location_id(value) if value else None


CLASSES = ("ECONOMY", "COMPACT", "MIDSIZE", "FULLSIZE", "SUV", "LUXURY", "MINIVAN", "TRUCK")  # the GraphQL enum VehicleClass


def _class_window(request) -> tuple:
    """(location_id, vehicle_class, start_at, end_at, dropoff_location_id or None) of a class request; ValueError when one is malformed."""
    location_id = _location_id(request.location_id)
    if request.vehicle_class not in CLASSES:
        raise ValueError(f"unknown vehicle_class {request.vehicle_class!r}")
    start_at, end_at = parse_datetime(request.start_at), parse_datetime(request.end_at)
    if end_at <= start_at:
        raise ValueError("end_at must be after start_at")
    return location_id, request.vehicle_class, start_at, end_at, _optional_location(request.dropoff_location_id)


class FleetServicer(fleet_pb2_grpc.FleetServiceServicer):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    async def GetVehicle(self, request, context):
        try:
            vehicle_id = _vehicle_id(request.vehicle_id)
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        async with self._sf() as session:
            found = (await session.execute(select(daily_rate(), Location.id, Location.airport_fee_cents, Vehicle.owner_id, Vehicle.instant_book,
                                                  Vehicle.pickup_address)
                                           .join_from(Vehicle, Location).where(Vehicle.id == vehicle_id))).one_or_none()
        if found is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, f"vehicle {request.vehicle_id} not found")
        rate, location_id, airport_fee, owner_id, instant_book, address = found
        return fleet_pb2.GetVehicleResponse(vehicle_id=str(vehicle_id), daily_rate_cents=rate, location_id=str(location_id), airport_fee_cents=airport_fee,
                                            owner_id=owner_id or "", instant_book=instant_book or not owner_id, pickup_address=address or "")

    async def CreateHold(self, request, context):
        try:
            vehicle_id = _vehicle_id(request.vehicle_id)
            start_at = parse_datetime(request.start_at)
            end_at = parse_datetime(request.end_at)
            if not request.reservation_id:
                raise ValueError("reservation_id is required")
            if end_at <= start_at:
                raise ValueError("end_at must be after start_at")
            location_id, dropoff = _optional_location(request.location_id), _optional_location(request.dropoff_location_id)
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        try:
            await holds.create_hold(self._sf, vehicle_id, start_at, end_at, request.reservation_id, request.confirmation_code, request.replaces,
                                    location_id, dropoff)
        except holds.VehicleNotFoundError:
            await context.abort(grpc.StatusCode.NOT_FOUND, f"vehicle {request.vehicle_id} not found")
        except holds.NotAllowedError as e:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, str(e))
        except holds.HoldOverlapError as e:
            await context.abort(grpc.StatusCode.ALREADY_EXISTS, str(e))
        return fleet_pb2.CreateHoldResponse()

    async def GetClassOffer(self, request, context):
        try:
            wanted = _class_window(request)
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        try:
            async with self._sf() as session:
                offer = await holds.class_offer(session, *wanted)
        except holds.UnknownDropoffError as e:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, str(e))
        if offer is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "no vehicle of this class is free")
        return fleet_pb2.GetClassOfferResponse(vehicle_id=str(offer.vehicle_id), daily_rate_cents=offer.daily_rate_cents, airport_fee_cents=offer.airport_fee_cents)

    async def CreateClassHold(self, request, context):
        try:
            wanted = _class_window(request)
            if not request.reservation_id:
                raise ValueError("reservation_id is required")
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        try:
            *window, dropoff = wanted
            offer = await holds.create_class_hold(self._sf, *window, request.reservation_id, request.confirmation_code, dropoff)
        except holds.UnknownDropoffError as e:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, str(e))
        except holds.HoldOverlapError as e:
            await context.abort(grpc.StatusCode.ALREADY_EXISTS, str(e))
        if offer is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "no vehicle of this class is free")
        return fleet_pb2.CreateClassHoldResponse(vehicle_id=str(offer.vehicle_id), daily_rate_cents=offer.daily_rate_cents, airport_fee_cents=offer.airport_fee_cents)

    async def GetLocation(self, request, context):
        try:
            location_id = _location_id(request.location_id)
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        async with self._sf() as session:
            if not holds.is_branch(await session.get(Location, location_id)):  # P9: a host's pick-up point is no drop-off
                await context.abort(grpc.StatusCode.NOT_FOUND, f"location {location_id} not found")
        return fleet_pb2.GetLocationResponse(location_id=str(location_id))

    async def MoveVehicle(self, request, context):
        await holds.move_vehicle(self._sf, request.reservation_id)
        return fleet_pb2.MoveVehicleResponse()

    async def ReleaseHold(self, request, context):
        await holds.release_hold(self._sf, request.reservation_id)
        return fleet_pb2.ReleaseHoldResponse()

    async def ListReservationHolds(self, request, context):
        try:
            created_before = parse_datetime(request.created_before)
            after = parse_id(request.page_token or "0")
            if after is None:
                raise ValueError(f"malformed page_token {request.page_token!r}")
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        keys, following = await holds.reservation_holds(self._sf, created_before, after)
        return fleet_pb2.ListReservationHoldsResponse(reservation_ids=keys, next_page_token="" if following is None else str(following))


async def start_grpc_server(session_factory: async_sessionmaker[AsyncSession], port: int = 0) -> tuple[grpc.aio.Server, int]:
    """Start serving (port 0 = pick a free one). Returns the server and the port."""
    server = grpc.aio.server()
    fleet_pb2_grpc.add_FleetServiceServicer_to_server(FleetServicer(session_factory), server)
    return server, await start_on_loopback(server, port)
