"""booking's view of fleet-service's gRPC API: status codes become exceptions (Design Doc 4.6)."""
from datetime import datetime
from typing import NamedTuple

import grpc

from sequoia_common.ids import is_unicode
from sequoia_common.scalars import format_datetime
from sequoia_proto.fleet.v1 import fleet_pb2, fleet_pb2_grpc

TIMEOUT_SECONDS = 10


class VehicleNotFoundError(Exception):
    pass


class VehicleUnavailableError(Exception):
    """Another hold overlaps the window."""


class LocationNotFoundError(Exception):
    """P7: the drop-off location does not exist."""


class HoldNotAllowedError(VehicleUnavailableError):
    """P6: the vehicle is retired, or cannot take the place of the one held now."""


class ClassUnavailableError(Exception):
    """P6: no vehicle of the class at the location is free for the whole window (also: no such location)."""


class FleetError(Exception):
    """fleet is unreachable or answered unexpectedly. Never a business answer such as 'unavailable'."""


class FleetUnreachableError(FleetError):
    """Only gRPC UNAVAILABLE and DEADLINE_EXCEEDED: the call did not get an answer."""


def _failure(call: str, e: grpc.aio.AioRpcError) -> FleetError:
    text = f"{call} failed: {e.code().name}"
    if e.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
        return FleetUnreachableError(text)
    return FleetError(text)


class Offer(NamedTuple):
    """A vehicle and what fleet says about its price."""

    vehicle_id: str
    daily_rate_cents: int
    location_id: str
    airport_fee_cents: int  # of that location (P7)
    owner_id: str = ""  # P9: the host's user id; "" for a company vehicle
    pickup_address: str = ""  # P9: the host's pick-up address; "" for a company vehicle
    instant_book: bool = True  # P9: false: a request waits for the host; always true for a company vehicle


class FleetClient:
    def __init__(self, channel: grpc.aio.Channel):
        self._stub = fleet_pb2_grpc.FleetServiceStub(channel)

    async def get_vehicle(self, vehicle_id: str, timeout: float = TIMEOUT_SECONDS) -> Offer:
        if not is_unicode(vehicle_id):  # protobuf cannot encode it
            raise VehicleNotFoundError(vehicle_id)
        try:
            reply = await self._stub.GetVehicle(fleet_pb2.GetVehicleRequest(vehicle_id=vehicle_id), timeout=timeout)
        except grpc.aio.AioRpcError as e:
            # INVALID_ARGUMENT here means a malformed id ("abc", ""): no such vehicle either.
            if e.code() in (grpc.StatusCode.NOT_FOUND, grpc.StatusCode.INVALID_ARGUMENT):
                raise VehicleNotFoundError(vehicle_id) from e
            raise _failure("GetVehicle", e) from e
        return Offer(vehicle_id, reply.daily_rate_cents, reply.location_id, reply.airport_fee_cents, reply.owner_id, reply.pickup_address, reply.instant_book)

    async def create_hold(self, vehicle_id: str, start_at: datetime, end_at: datetime, reservation_id: str,
                          timeout: float = TIMEOUT_SECONDS, *, confirmation_code: str = "", replaces: str = "",
                          location_id: str = "", dropoff_location_id: str = "") -> None:
        if not is_unicode(vehicle_id):
            raise VehicleNotFoundError(vehicle_id)
        request = fleet_pb2.CreateHoldRequest(
            vehicle_id=vehicle_id, start_at=format_datetime(start_at), end_at=format_datetime(end_at),
            reservation_id=reservation_id, confirmation_code=confirmation_code, replaces=replaces, location_id=location_id,
            dropoff_location_id=dropoff_location_id,
        )
        try:
            await self._stub.CreateHold(request, timeout=timeout)
        except grpc.aio.AioRpcError as e:
            if e.code() == grpc.StatusCode.ALREADY_EXISTS:
                raise VehicleUnavailableError(vehicle_id) from e
            if e.code() == grpc.StatusCode.FAILED_PRECONDITION:
                raise HoldNotAllowedError(vehicle_id) from e
            if e.code() in (grpc.StatusCode.NOT_FOUND, grpc.StatusCode.INVALID_ARGUMENT):  # as in get_vehicle
                raise VehicleNotFoundError(vehicle_id) from e
            raise _failure("CreateHold", e) from e

    async def get_class_offer(self, location_id: str, vehicle_class: str, start_at: datetime, end_at: datetime,
                              timeout: float = TIMEOUT_SECONDS, *, dropoff_location_id: str = "") -> Offer:
        """P6: the example vehicle."""
        return await self._by_class("GetClassOffer", fleet_pb2.GetClassOfferRequest, location_id, vehicle_class, start_at, end_at, timeout,
                                    dropoff_location_id=dropoff_location_id)

    async def create_class_hold(self, location_id: str, vehicle_class: str, start_at: datetime, end_at: datetime, reservation_id: str,
                                timeout: float = TIMEOUT_SECONDS, *, confirmation_code: str = "", dropoff_location_id: str = "") -> Offer:
        """P6: the vehicle that is held now."""
        return await self._by_class("CreateClassHold", fleet_pb2.CreateClassHoldRequest, location_id, vehicle_class, start_at, end_at, timeout,
                                    reservation_id=reservation_id, confirmation_code=confirmation_code, dropoff_location_id=dropoff_location_id)

    async def _by_class(self, call: str, request, location_id: str, vehicle_class: str, start_at: datetime, end_at: datetime,
                        timeout: float, **more) -> Offer:
        if not is_unicode(location_id):
            raise ClassUnavailableError(vehicle_class)
        try:
            reply = await getattr(self._stub, call)(request(
                location_id=location_id, vehicle_class=vehicle_class, start_at=format_datetime(start_at), end_at=format_datetime(end_at), **more,
            ), timeout=timeout)
        except grpc.aio.AioRpcError as e:
            if e.code() in (grpc.StatusCode.NOT_FOUND, grpc.StatusCode.INVALID_ARGUMENT):  # a malformed location id is an unknown one
                raise ClassUnavailableError(vehicle_class) from e
            raise _failure(call, e) from e
        return Offer(reply.vehicle_id, reply.daily_rate_cents, location_id, reply.airport_fee_cents)

    async def check_location(self, location_id: str, timeout: float = TIMEOUT_SECONDS) -> None:
        """P7: LocationNotFoundError when there is none with this id."""
        if not is_unicode(location_id):
            raise LocationNotFoundError(location_id)
        try:
            await self._stub.GetLocation(fleet_pb2.GetLocationRequest(location_id=location_id), timeout=timeout)
        except grpc.aio.AioRpcError as e:
            if e.code() in (grpc.StatusCode.NOT_FOUND, grpc.StatusCode.INVALID_ARGUMENT):
                raise LocationNotFoundError(location_id) from e
            raise _failure("GetLocation", e) from e

    async def move_vehicle(self, hold: str, timeout: float = TIMEOUT_SECONDS) -> None:
        """P7: the vehicle of this one-way hold belongs to the drop-off location now. Repeating it changes nothing."""
        try:
            await self._stub.MoveVehicle(fleet_pb2.MoveVehicleRequest(reservation_id=hold), timeout=timeout)
        except grpc.aio.AioRpcError as e:
            raise _failure("MoveVehicle", e) from e

    async def release_hold(self, reservation_id: str, timeout: float = TIMEOUT_SECONDS) -> None:
        try:
            await self._stub.ReleaseHold(fleet_pb2.ReleaseHoldRequest(reservation_id=reservation_id), timeout=timeout)
        except grpc.aio.AioRpcError as e:
            raise _failure("ReleaseHold", e) from e

    async def list_reservation_holds(self, created_before: datetime, page: str, timeout: float = TIMEOUT_SECONDS) -> tuple[list[str], str]:
        """P6: one page of hold keys, and what to pass as `page` for the next ("" after the last)."""
        request = fleet_pb2.ListReservationHoldsRequest(created_before=format_datetime(created_before), page_token=page)
        try:
            reply = await self._stub.ListReservationHolds(request, timeout=timeout)
        except grpc.aio.AioRpcError as e:
            raise _failure("ListReservationHolds", e) from e
        return list(reply.reservation_ids), reply.next_page_token
