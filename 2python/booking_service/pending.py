"""What fleet and payment still have to hear about a reservation that has ended (P7). The status change writes the pending flags in the
same UPDATE, so a call that gets lost is made again: at once by the request, then every minute by the job. Every call is idempotent.
"""
import asyncio
import contextlib
import logging
import time
from dataclasses import dataclass

from sqlalchemy import or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from booking_service.changes import release
from booking_service.db import commit_by
from booking_service.fleet_client import FleetClient, FleetError
from booking_service.models import Reservation
from booking_service.payment_client import PaymentClient, PaymentError, PaymentUnreachableError

log = logging.getLogger(__name__)

EVERY_SECONDS = 60
CALL_SECONDS = 3
NOTE_SECONDS = 1
ROUND_SECONDS = 30  # what is left then waits for the next minute
MOST_AT_ONCE = 1000


async def settle(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, payments: PaymentClient, row: Reservation) -> Reservation:
    """Make the calls `row` still waits for, and note which are done. The row as it is then; a flag stays when its call fails."""
    moved, paid = await asyncio.gather(_move(fleet, row), _pay(payments, row))
    done = {name: False for name, ok in (("move_pending", moved), ("payment_pending", paid)) if ok}
    return await _note(sessions, row, done) if done else row


async def _move(fleet: FleetClient, row: Reservation) -> bool:
    """A one-way rental is back: the vehicle belongs to the drop-off location, and is free again."""
    if not row.move_pending:
        return False
    try:
        await fleet.move_vehicle(row.hold, CALL_SECONDS)
    except FleetError:
        log.warning("MoveVehicle failed for reservation %s; next try within a minute", row.id, exc_info=True)
        return False
    await release(fleet, row.hold)  # card P10-L1: fleet knows where the vehicle is, so the hold ends with the return
    return True


async def _pay(payments: PaymentClient, row: Reservation) -> bool:
    """Returned: take the final total. Cancelled or never picked up: give the authorization back."""
    if not row.payment_pending:
        return False
    try:
        if row.status == "COMPLETED":
            await payments.capture(f"{row.id}:capture", row.id, row.authorization_key or "", row.final_total_cents, CALL_SECONDS,
                                   *host_share(row))
        else:
            await payments.void(row.authorization_key, row.id, CALL_SECONDS)
        return True
    except PaymentError as e:
        # An unexpected answer is an error: the next tries will most likely get it, too.
        log.log(logging.WARNING if isinstance(e, PaymentUnreachableError) else logging.ERROR,
                "the payment of reservation %s (%s) is not settled; next try within a minute", row.id, row.status, exc_info=True)
        return False


def host_share(row: Reservation) -> tuple[str, int]:
    """P10, card D3: the host and the share base, the rent before tax plus the late fee; ("", 0) for a company vehicle. The same
    numbers on every try, so a capture made again is the same capture."""
    if row.host_id is None:
        return "", 0
    return row.host_id, row.subtotal_cents + (row.late_fee_cents or 0)


async def _note(sessions: async_sessionmaker[AsyncSession], row: Reservation, done: dict[str, bool]) -> Reservation:
    try:
        async with sessions() as session:
            connection = await session.connection()
            if connection.dialect.name == "sqlite":  # [SWITCH: LOCK_WAIT] Postgres waits for the row's lock only
                await connection.exec_driver_sql(f"PRAGMA busy_timeout = {NOTE_SECONDS * 1000}")  # the checkout sets it back
            now = await session.scalar(update(Reservation).where(Reservation.id == row.id).values(**done).returning(Reservation))
            await commit_by(session, time.monotonic() + NOTE_SECONDS, "noted")
            return now
    except (SQLAlchemyError, TimeoutError):  # the calls are made again, which changes nothing
        log.warning("could not note what is done for reservation %s", row.id, exc_info=True)
        return row


@dataclass
class Place:
    """Where the job's next round begins: after the reservation the last round began last (PR #14 finding 1). Without it, calls
    that keep timing out at the lowest ids used up every round, and the reservations after them were never settled."""
    after: str = ""


async def settle_all(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, payments: PaymentClient,
                     stop: asyncio.Event | None = None, place: Place | None = None) -> int:
    """One round of the job: how many reservations wait for nothing any more. After `stop` no further one is begun.
    With `place`, the round begins after `place.after` and goes round to the lowest ids; without it, at the lowest id."""
    stop_at = time.monotonic() + ROUND_SECONDS
    after = place.after if place else ""
    waiting = or_(Reservation.move_pending, Reservation.payment_pending)
    async with sessions() as session:
        rows = list((await session.scalars(select(Reservation).where(waiting, Reservation.id > after)
                                           .order_by(Reservation.id).limit(MOST_AT_ONCE))).all())
        if after and len(rows) < MOST_AT_ONCE:
            rows += (await session.scalars(select(Reservation).where(waiting, Reservation.id <= after)
                                           .order_by(Reservation.id).limit(MOST_AT_ONCE - len(rows)))).all()
    done = 0
    for row in rows:
        if time.monotonic() >= stop_at or (stop is not None and stop.is_set()):
            break
        if place is not None:
            place.after = row.id
        now = await settle(sessions, fleet, payments, row)
        done += not (now.move_pending or now.payment_pending)
    return done


async def run_every_minute(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, payments: PaymentClient, stop: asyncio.Event) -> None:
    """Until `stop` is set; a round that has begun ends after the reservation it is at. One failed round does not end it."""
    place = Place()
    while True:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), EVERY_SECONDS)
        if stop.is_set():
            return
        try:
            done = await settle_all(sessions, fleet, payments, stop, place)
            if done:
                log.info("settled %d reservation(s)", done)
        except Exception:
            log.exception("settling failed; next try in %d s", EVERY_SECONDS)
