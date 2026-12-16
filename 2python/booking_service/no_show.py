"""Nobody came for the vehicle (P5, cards D4 and D5): CONFIRMED -> NO_SHOW after the grace period, then release the hold."""
import asyncio
import contextlib
import logging
import os
import sqlite3
import time
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from booking_service.fleet_client import FleetClient, FleetError
from booking_service import pending
from booking_service.models import Reservation
from booking_service.payment_client import PaymentClient

log = logging.getLogger(__name__)

EVERY_SECONDS = 60
MARK_SECONDS = 4  # with RELEASE_TIMEOUT_SECONDS and pending.NOTE_SECONDS at most about 8 s, below the gateway's 10 s (1java: the same four)
MOST_AT_ONCE = 1000  # reservations read by one call, the longest overdue first
RELEASE_TIMEOUT_SECONDS = 3
RELEASES_AT_ONCE = 10
SETTLED_BY = (Reservation.id, Reservation.hold_key, Reservation.status, Reservation.authorization_key, Reservation.payment_pending,
              Reservation.move_pending)  # what the release and pending.settle look at
STOP_SECONDS = 5  # how long a stopping service waits for the round in progress (1java: NoShows.stop)


def load_grace() -> timedelta:
    """NO_SHOW_GRACE_HOURS, default 24: a whole number from 0 on; anything else refuses to start."""
    text = os.environ.get("NO_SHOW_GRACE_HOURS", "").strip() or "24"
    if not (text.isascii() and text.isdigit() and len(text) <= 6):
        raise RuntimeError(f"NO_SHOW_GRACE_HOURS must be a whole number of hours from 0 on, not {text!r}")
    return timedelta(hours=int(text))


@contextlib.asynccontextmanager
async def _until(sessions: async_sessionmaker[AsyncSession], stop_at: float):
    """One connection for the whole round; TimeoutError when the pool has none free before `stop_at`. Each statement is its
    own transaction and waits for SQLite's lock until `stop_at` at the latest, not for the usual 5 s."""
    async with asyncio.timeout(stop_at - time.monotonic()):
        conn = await sessions.kw["bind"].connect()
    async with contextlib.aclosing(conn):
        usual = (await conn.exec_driver_sql("PRAGMA busy_timeout")).scalar_one()

        async def execute(statement):
            left = max(0, round((stop_at - time.monotonic()) * 1000))
            await conn.exec_driver_sql(f"PRAGMA busy_timeout = {left}")
            result = await conn.execute(statement)
            await conn.commit()
            return result

        try:
            yield execute
        finally:  # the connection goes back to the pool
            await conn.rollback()
            await conn.exec_driver_sql(f"PRAGMA busy_timeout = {usual}")


async def mark_no_shows(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, payments: PaymentClient, now: datetime, grace: timedelta) -> int:
    """How many this call marked. A pick-up or cancel at the same moment wins or loses on the status in the UPDATE.

    Bounded, so that Staff get an answer before the gateway's 10 s are over: MARK_SECONDS from the start of the call no
    further reservation is marked, waits for a pooled connection and for SQLite's lock included (the next call or the next minute takes the rest), and
    everything this call marked is released before it returns.
    """
    stop_at = time.monotonic() + MARK_SECONDS
    slots = asyncio.Semaphore(RELEASES_AT_ONCE)
    releases: list[asyncio.Task] = []

    async def let_go(hold: str) -> None:
        try:
            await fleet.release_hold(hold, RELEASE_TIMEOUT_SECONDS)
        except (FleetError, asyncio.CancelledError) as e:
            # Not retried: the reservation is no longer CONFIRMED. The hold is an orphan, never a double booking.
            log.error("ReleaseHold failed for no-show reservation %s", hold, exc_info=True)
            if isinstance(e, asyncio.CancelledError):  # the service gave up waiting for this round
                raise

    async def release(row: Reservation) -> None:
        try:  # Design Doc 4.4: the status is committed first, then the hold is released and the authorization given back (P7)
            await asyncio.gather(let_go(row.hold), pending.settle(sessions, fleet, payments, row))
        finally:
            slots.release()

    try:
        async with _until(sessions, stop_at) as execute:
            late = (await execute(select(Reservation.id).where(
                Reservation.status == "CONFIRMED", Reservation.pickup_at < now - grace,
            ).order_by(Reservation.pickup_at).limit(MOST_AT_ONCE))).scalars().all()
            for reservation_id in late:
                await slots.acquire()
                if time.monotonic() >= stop_at:
                    break
                row = (await execute(update(Reservation).where(
                    Reservation.id == reservation_id, Reservation.status == "CONFIRMED", Reservation.pickup_at < now - grace,
                ).values(status="NO_SHOW", payment_pending=Reservation.authorization_key.is_not(None)).returning(*SETTLED_BY))).one_or_none()
                if row is not None:  # as it is now: the customer may have changed the dates meanwhile (P6)
                    releases.append(asyncio.create_task(release(Reservation(**row._mapping))))
                else:
                    slots.release()
    except asyncio.CancelledError:  # the service gave up waiting for this round, wherever it was
        for task in releases:
            task.cancel()
        raise
    except TimeoutError:
        log.warning("the no-show round stopped early: no free database connection")
    except OperationalError as e:
        if getattr(e.orig, "sqlite_errorcode", None) != sqlite3.SQLITE_BUSY:
            raise
        log.warning("the no-show round stopped early: another writer held the database; marked %d", len(releases))
    finally:  # also when an UPDATE fails: what is marked is released
        await asyncio.gather(*releases)
    return len(releases)


async def run_every_minute(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, payments: PaymentClient, clock, grace: timedelta,
                           stop: asyncio.Event) -> None:
    """The background job, until `stop` is set; a round that has begun is finished first. One failed round does not end it."""
    while True:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), EVERY_SECONDS)
        if stop.is_set():
            return
        try:
            marked = await mark_no_shows(sessions, fleet, payments, clock(), grace)
            if marked:
                log.info("marked %d no-show reservation(s)", marked)
        except Exception:
            log.exception("the no-show job failed; next try in %d s", EVERY_SECONDS)
