"""What Staff do to a reservation (P5): pick-up and return. The only place that writes ACTIVE and COMPLETED.

Every status change is one UPDATE that names the status it starts from, so of two at the same time only one changes a row.
"""
from datetime import datetime

from sqlalchemy import ColumnElement, false, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from booking_service.models import Reservation
from sequoia_common.ids import is_unicode
from sequoia_common.late_fee import late_fee_cents

MAX_FUEL = 8


class NotFoundError(Exception):
    pass


class InvalidTransitionError(Exception):
    """The reservation is not in the status this change starts from."""


class InvalidReadingError(Exception):
    pass


def has_code(code: str) -> ColumnElement[bool]:
    return Reservation.confirmation_code == code if is_unicode(code) else false()


def check_readings(odometer: int, fuel: int) -> None:
    if odometer < 0 or not 0 <= fuel <= MAX_FUEL:
        raise InvalidReadingError


async def pick_up(sessions: async_sessionmaker[AsyncSession], code: str, odometer: int, fuel: int, now: datetime) -> Reservation:
    check_readings(odometer, fuel)
    return await _change(sessions, code, "CONFIRMED", status="ACTIVE", picked_up_at=now, odometer_out=odometer, fuel_out=fuel)


async def return_vehicle(sessions: async_sessionmaker[AsyncSession], code: str, odometer: int, fuel: int, now: datetime) -> Reservation:
    check_readings(odometer, fuel)
    async with sessions() as session:
        row = await session.scalar(select(Reservation).where(has_code(code)))
    if row is None:
        raise NotFoundError
    if row.status != "ACTIVE":
        raise InvalidTransitionError
    if odometer < row.odometer_out:  # fixed since pick-up, so reading it before the UPDATE is safe
        raise InvalidReadingError
    late_fee = late_fee_cents(row.return_at, now, row.daily_rate_cents)
    return await _change(sessions, code, "ACTIVE", status="COMPLETED", returned_at=now, odometer_in=odometer, fuel_in=fuel,
                         late_fee_cents=late_fee, final_total_cents=row.total_cents + late_fee)


async def _change(sessions: async_sessionmaker[AsyncSession], code: str, from_status: str, **values) -> Reservation:
    async with sessions() as session:
        row = await session.scalar(
            update(Reservation).where(has_code(code), Reservation.status == from_status)
            .values(**values).returning(Reservation))
        await session.commit()
        if row is not None:
            return row
        known = await session.scalar(select(Reservation.id).where(has_code(code)))
    raise NotFoundError if known is None else InvalidTransitionError
