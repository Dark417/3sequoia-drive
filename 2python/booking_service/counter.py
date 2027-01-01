"""What Staff do to a reservation (P5): pick-up and return. The only place that writes ACTIVE and COMPLETED.

Every status change is one UPDATE that names the status it starts from, so of two at the same time only one changes a row.
"""
import time
from datetime import datetime

from sqlalchemy import ColumnElement, exists, false, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from booking_service import db
from booking_service.changes import replace_hold
from booking_service.fleet_client import FleetClient, HoldNotAllowedError, VehicleNotFoundError, VehicleUnavailableError
from booking_service.models import Reservation
from sequoia_common.ids import is_unicode
from sequoia_common.late_fee import late_fee_cents

MAX_FUEL = 8
SWAP_HOLD_SECONDS, SWAP_SECONDS = 4, 8  # as changeReservationDates: with the release of the old hold below the gateway's 10 s


class NotFoundError(Exception):
    pass


class InvalidTransitionError(Exception):
    """The reservation is not in the status this change starts from."""


class InvalidReadingError(Exception):
    pass


class InvalidSwapError(Exception):
    """P6: not booked by class, or the other vehicle is unknown, retired, of another class or at another location."""


class NotReturnedError(Exception):
    """P6: another reservation has the vehicle and is still ACTIVE."""


def is_back(vehicle_id) -> ColumnElement[bool]:
    """No reservation is ACTIVE with this vehicle. Part of the UPDATE that hands it over, so of two at once only one succeeds."""
    other = aliased(Reservation)
    return ~exists().where(other.vehicle_id == vehicle_id, other.status == "ACTIVE")


def has_code(code: str) -> ColumnElement[bool]:
    return Reservation.confirmation_code == code if is_unicode(code) else false()


def check_readings(odometer: int, fuel: int) -> None:
    if odometer < 0 or not 0 <= fuel <= MAX_FUEL:
        raise InvalidReadingError


async def pick_up(sessions: async_sessionmaker[AsyncSession], code: str, odometer: int, fuel: int, now: datetime,
                  fleet: FleetClient | None = None, vehicle_id: str | None = None) -> Reservation:
    """`vehicle_id` (P6): hand over this vehicle; another one than the assigned is a swap, which also passes on the errors of
    FleetClient.create_hold.
    P7, card PR14-R2-1: an early pick-up of a one-way rental raises VehicleUnavailableError while another CONFIRMED reservation of
    the vehicle starts before it and ends after `now`."""
    check_readings(odometer, fuel)
    values = {"status": "ACTIVE", "picked_up_at": now, "odometer_out": odometer, "fuel_out": fuel}
    began = time.monotonic()  # before the first read: it may wait for a connection, too
    row = await _read(sessions, code, "CONFIRMED")
    handed = row.vehicle_id if vehicle_id is None else vehicle_id
    # Card PR14-R2-1: a one-way vehicle picked up early leaves now, so no booking before this one may still need it here.
    in_time = [no_booking_before(handed, row, now)] if row.one_way_to and now < row.pickup_at else []
    if handed != row.vehicle_id:
        if row.booked_class is None:
            raise InvalidSwapError
        try:
            changed = await replace_hold(sessions, fleet, row, handed, row.pickup_at, row.return_at, began + SWAP_HOLD_SECONDS,
                                         began + SWAP_SECONDS, is_back(handed), *in_time, **values)
        except (HoldNotAllowedError, VehicleNotFoundError):
            raise InvalidSwapError from None
        if changed is None:  # booked before; not back; or cancelled, handed over or given other dates at the same moment
            raise await _why_not(sessions, code, handed, in_time, swapped=True)
        return changed
    try:
        return await _change(sessions, code, "CONFIRMED", is_back(Reservation.vehicle_id), *in_time, **values)
    except InvalidTransitionError:
        raise await _why_not(sessions, code, handed, in_time) from None


def no_booking_before(vehicle_id: str, row: Reservation, now: datetime) -> ColumnElement[bool]:
    """P7, card PR14-R2-1: no other CONFIRMED reservation of the vehicle starts before `row` and ends after `now`. Part of the
    UPDATE that hands the vehicle over, as is_back."""
    other = aliased(Reservation)
    return ~exists().where(other.vehicle_id == vehicle_id, other.status == "CONFIRMED", other.id != row.id,
                           other.pickup_at < row.pickup_at, other.return_at > now)


async def _why_not(sessions: async_sessionmaker[AsyncSession], code: str, vehicle_id: str, in_time: list[ColumnElement[bool]],
                   swapped: bool = False) -> Exception:
    """The error of a hand-over that changed no row; VEHICLE_UNAVAILABLE comes before VEHICLE_NOT_RETURNED (the contract's order)."""
    if not swapped:
        await _read(sessions, code, "CONFIRMED")  # raises when it is the status
    if in_time and not await _holds(sessions, in_time[0]):
        return VehicleUnavailableError(vehicle_id)
    if swapped and await _holds(sessions, is_back(vehicle_id)):
        return InvalidTransitionError()
    return NotReturnedError()


async def return_vehicle(sessions: async_sessionmaker[AsyncSession], code: str, odometer: int, fuel: int, now: datetime) -> Reservation:
    check_readings(odometer, fuel)
    row = await _read(sessions, code, "ACTIVE")
    if odometer < row.odometer_out:  # fixed since pick-up, so reading it before the UPDATE is safe
        raise InvalidReadingError
    late_fee = late_fee_cents(row.return_at, now, row.daily_rate_cents)
    return await _change(sessions, code, "ACTIVE", status="COMPLETED", returned_at=now, odometer_in=odometer, fuel_in=fuel,
                         late_fee_cents=late_fee, final_total_cents=row.total_cents + late_fee, move_pending=row.one_way_to != "", payment_pending=True)


async def _holds(sessions: async_sessionmaker[AsyncSession], condition: ColumnElement[bool]) -> bool:
    async with sessions() as session:
        return bool(await session.scalar(select(condition)))


async def _read(sessions: async_sessionmaker[AsyncSession], code: str, status: str) -> Reservation:
    async with sessions() as session:
        row = await session.scalar(select(Reservation).where(has_code(code)))
    if row is None:
        raise NotFoundError
    if row.status != status:
        raise InvalidTransitionError
    return row


async def _change(sessions: async_sessionmaker[AsyncSession], code: str, from_status: str, *only_if: ColumnElement[bool], **values) -> Reservation:
    async with sessions() as session:
        if only_if:
            await db.lock_vehicle(session, has_code(code))
        row = await session.scalar(
            update(Reservation).where(has_code(code), Reservation.status == from_status, *only_if)
            .values(**values).returning(Reservation))
        await session.commit()
        if row is not None:
            return row
        known = await session.scalar(select(Reservation.id).where(has_code(code)))
    raise NotFoundError if known is None else InvalidTransitionError
