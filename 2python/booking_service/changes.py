"""Give a CONFIRMED reservation another hold (P6): other dates, or another vehicle at the counter.

Three steps, so that a live reservation always has a hold (docs/proposals/P6 Plan.md 2.1): take the new hold, change the row,
release the old hold. Stopping after any step leaves one hold too many, never one too few; the clean-up (P6-F9) takes it away.
P7: a new total is authorized after the new hold and the old authorization is given back with the old hold, by the same rule.
"""
import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy import ColumnElement, func, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from booking_service import db
from booking_service.fleet_client import FleetClient, FleetError, FleetUnreachableError
from booking_service.models import LineItem, Reservation
from booking_service.payment_client import DeclinedError, PaymentClient, PaymentError

log = logging.getLogger(__name__)

UNDO_SECONDS = 1
AUTHORIZE_SECONDS = 3  # the bank's time, of a booking too


def holds_with(hold: str):
    """SQL condition: the hold the reservation relies on is still this one."""
    return func.coalesce(Reservation.hold_key, Reservation.id) == hold


async def replace_hold(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, row: Reservation, vehicle_id: str, start_at: datetime,
                       end_at: datetime, hold_by: float, commit_by: float, *only_if: ColumnElement[bool], still_allowed: Callable[[], bool] = lambda: True,
                       held: Callable[[], Awaitable[None]] | None = None, line_items: list[LineItem] | None = None, payments: PaymentClient | None = None, **values) -> Reservation | None:
    """The changed row; None when the reservation is not CONFIRMED with `row`'s hold any more, or a condition of `only_if` does
    not hold, or `still_allowed` says no once the write lock is there (nothing is changed then).

    `hold_by` and `commit_by` are time.monotonic() values: the limit of CreateHold, and after which nothing is committed.
    `payments` (P7): also authorize the new `total_cents`; a reservation from before P7 has no card, and stays without an authorization.
    `held` (P9, PR #15 round 6) runs once the new hold is written; what it raises is passed on, and the new hold is released.
    The errors of FleetClient.create_hold and `authorize` are passed on.
    """
    attempt = uuid.uuid4().hex  # new for every attempt: two at the same time must never share a hold
    new, new_key = f"{row.id}#{attempt}", None
    try:
        await fleet.create_hold(vehicle_id, start_at, end_at, new, hold_by - time.monotonic(),
                                confirmation_code=row.confirmation_code, replaces=row.hold, dropoff_location_id=row.one_way_to)
    except FleetUnreachableError:  # no answer: fleet may have written the hold all the same
        await release(fleet, new)
        raise
    if held is not None:
        try:
            await held()
        except Exception:
            await release(fleet, new)
            raise
    if payments is not None and row.authorization_key is not None:
        new_key = f"{row.id}:auth:{attempt}"
        try:
            left = commit_by - time.monotonic()
            if left <= 0:
                raise TimeoutError("the database was busy for too long; nothing is changed")
            await authorize(payments, new_key, row.id, values["total_cents"], row.payment_method, min(AUTHORIZE_SECONDS, left))
        except (DeclinedError, PaymentError, TimeoutError):
            await release(fleet, new)
            raise
        values["authorization_key"] = new_key

    async def give_back(hold: str, key: str | None) -> None:
        await asyncio.gather(release(fleet, hold), *([void(payments, key, row.id)] if new_key else []))

    changed = None
    try:
        async with sessions() as session:
            if only_if:
                await db.lock_vehicle(session, Reservation.id == row.id, vehicle_id)
            changed = await session.scalar(update(Reservation).where(
                Reservation.id == row.id, Reservation.status == "CONFIRMED", holds_with(row.hold), *only_if,
            ).values(hold_key=new, vehicle_id=vehicle_id, **values).returning(Reservation))
            if changed is not None and not still_allowed():
                changed = None  # and the session rolls back
            elif changed is not None:
                if line_items is not None:  # P7: the new price has lines of its own
                    changed.line_items = line_items
                await db.commit_by(session, commit_by, "changed")
    except TimeoutError:
        changed = None  # nothing is written
        raise
    finally:
        if changed is None:  # a commit that failed keeps both holds: the row may be written
            await give_back(new, new_key)
    if changed is not None:
        await give_back(row.hold, row.authorization_key)
    return changed


async def authorize(payments: PaymentClient, key: str, reservation_id: str, cents: int, card: str, timeout: float) -> None:
    """DeclinedError or PaymentError: nothing stays authorized under `key`, however late the bank answers."""
    try:
        await payments.authorize(key, reservation_id, cents, card, timeout)
    except PaymentError:  # no answer, or a strange one: it may be written all the same
        await void(payments, key, reservation_id)
        raise


async def void(payments: PaymentClient, key: str, reservation_id: str) -> None:
    try:
        await payments.void(key, reservation_id, UNDO_SECONDS)
    except PaymentError:  # an orphan authorization; the clean-up gives it back
        log.warning("Void failed for %s", key, exc_info=True)


async def release(fleet: FleetClient, hold: str) -> None:
    try:
        await fleet.release_hold(hold, UNDO_SECONDS)
    except FleetError:  # an orphan hold, never a double booking
        log.warning("ReleaseHold failed for %s", hold, exc_info=True)
