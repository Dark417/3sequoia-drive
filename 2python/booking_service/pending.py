"""What other services still have to hear about a reservation that has ended (P7). The status change writes the pending flag in the same
UPDATE, so a call that gets lost is made again: at once by the request, then every minute by the job. Every call is idempotent.
"""
import asyncio
import contextlib
import logging
import time

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from booking_service.fleet_client import FleetClient, FleetError
from booking_service.models import Reservation

log = logging.getLogger(__name__)

EVERY_SECONDS = 60
CALL_SECONDS = 3
ROUND_SECONDS = 30  # what is left then waits for the next minute
MOST_AT_ONCE = 1000


async def settle(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, row: Reservation) -> Reservation:
    """Make the calls `row` still waits for, and note which are done. The row as it is then; the flags stay when a call fails."""
    if not row.move_pending:
        return row
    try:
        await fleet.move_vehicle(row.hold, CALL_SECONDS)
    except FleetError:
        log.warning("MoveVehicle failed for reservation %s; next try within a minute", row.id, exc_info=True)
        return row
    return await _note(sessions, row, move_pending=False)


async def _note(sessions: async_sessionmaker[AsyncSession], row: Reservation, **done) -> Reservation:
    try:
        async with sessions() as session:
            now = await session.scalar(update(Reservation).where(Reservation.id == row.id).values(**done).returning(Reservation))
            await session.commit()
            return now
    except (SQLAlchemyError, TimeoutError):  # the calls are made again, which changes nothing
        log.warning("could not note what is done for reservation %s", row.id, exc_info=True)
        return row


async def settle_all(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient) -> int:
    """One round of the job: how many reservations wait for nothing any more."""
    stop_at = time.monotonic() + ROUND_SECONDS
    async with sessions() as session:
        rows = (await session.scalars(select(Reservation).where(Reservation.move_pending).order_by(Reservation.id).limit(MOST_AT_ONCE))).all()
    done = 0
    for row in rows:
        if time.monotonic() >= stop_at:
            break
        done += not (await settle(sessions, fleet, row)).move_pending
    return done


async def run_every_minute(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, stop: asyncio.Event) -> None:
    """Until `stop` is set; a round that has begun is finished first. One failed round does not end it."""
    while True:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), EVERY_SECONDS)
        if stop.is_set():
            return
        try:
            done = await settle_all(sessions, fleet)
            if done:
                log.info("settled %d reservation(s)", done)
        except Exception:
            log.exception("settling failed; next try in %d s", EVERY_SECONDS)
