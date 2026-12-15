"""Nobody came for the vehicle (P5, cards D4 and D5): CONFIRMED -> NO_SHOW after the grace period, then release the hold."""
import asyncio
import contextlib
import logging
import os
import time
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from booking_service.fleet_client import FleetClient, FleetError
from booking_service.models import Reservation

log = logging.getLogger(__name__)

EVERY_SECONDS = 60
MARK_SECONDS = 4  # with RELEASE_TIMEOUT_SECONDS at most about 7 s, below the gateway's 10 s (1java: the same three)
RELEASE_TIMEOUT_SECONDS = 3
RELEASES_AT_ONCE = 10
STOP_SECONDS = 5  # how long a stopping service waits for the round in progress (1java: NoShows.stop)


def load_grace() -> timedelta:
    """NO_SHOW_GRACE_HOURS, default 24: a whole number from 0 on; anything else refuses to start."""
    text = os.environ.get("NO_SHOW_GRACE_HOURS", "").strip() or "24"
    if not (text.isascii() and text.isdigit() and len(text) <= 6):
        raise RuntimeError(f"NO_SHOW_GRACE_HOURS must be a whole number of hours from 0 on, not {text!r}")
    return timedelta(hours=int(text))


async def mark_no_shows(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, now: datetime, grace: timedelta) -> int:
    """How many this call marked. A pick-up or cancel at the same moment wins or loses on the status in the UPDATE.

    Bounded, so that Staff get an answer before the gateway's 10 s are over: after MARK_SECONDS no further reservation is
    marked (the next call or the next minute takes the rest), and everything this call marked is released before it returns.
    """
    async with sessions() as session:
        late = (await session.scalars(select(Reservation.id).where(
            Reservation.status == "CONFIRMED", Reservation.pickup_at < now - grace))).all()
    stop_at = time.monotonic() + MARK_SECONDS
    slots = asyncio.Semaphore(RELEASES_AT_ONCE)
    releases: list[asyncio.Task] = []

    async def release(reservation_id: str) -> None:
        try:  # Design Doc 4.4: the status is committed first, then the hold is released
            await fleet.release_hold(reservation_id, RELEASE_TIMEOUT_SECONDS)
        except (FleetError, asyncio.CancelledError) as e:
            # Not retried: the reservation is no longer CONFIRMED. The hold is an orphan, never a double booking.
            log.error("ReleaseHold failed for no-show reservation %s", reservation_id, exc_info=True)
            if isinstance(e, asyncio.CancelledError):  # the service gave up waiting for this round
                raise
        finally:
            slots.release()

    try:
        for reservation_id in late:
            await slots.acquire()
            if time.monotonic() >= stop_at:
                break
            async with sessions() as session:
                result = await session.execute(update(Reservation).where(
                    Reservation.id == reservation_id, Reservation.status == "CONFIRMED").values(status="NO_SHOW"))
                await session.commit()
            if result.rowcount == 1:
                releases.append(asyncio.create_task(release(reservation_id)))
            else:
                slots.release()
    finally:  # also when an UPDATE fails: what is marked is released
        await asyncio.gather(*releases)
    return len(releases)


async def run_every_minute(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, clock, grace: timedelta,
                           stop: asyncio.Event) -> None:
    """The background job, until `stop` is set; a round that has begun is finished first. One failed round does not end it."""
    while True:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), EVERY_SECONDS)
        if stop.is_set():
            return
        try:
            marked = await mark_no_shows(sessions, fleet, clock(), grace)
            if marked:
                log.info("marked %d no-show reservation(s)", marked)
        except Exception:
            log.exception("the no-show job failed; next try in %d s", EVERY_SECONDS)
