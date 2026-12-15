"""Nobody came for the vehicle (P5, cards D4 and D5): CONFIRMED -> NO_SHOW after the grace period, then release the hold."""
import asyncio
import logging
import os
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from booking_service.fleet_client import FleetClient, FleetError
from booking_service.models import Reservation

log = logging.getLogger(__name__)

EVERY_SECONDS = 60


def load_grace() -> timedelta:
    """NO_SHOW_GRACE_HOURS, default 24: a whole number from 0 on; anything else refuses to start."""
    text = os.environ.get("NO_SHOW_GRACE_HOURS", "").strip() or "24"
    if not (text.isascii() and text.isdigit() and len(text) <= 6):
        raise RuntimeError(f"NO_SHOW_GRACE_HOURS must be a whole number of hours from 0 on, not {text!r}")
    return timedelta(hours=int(text))


async def mark_no_shows(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, now: datetime, grace: timedelta) -> int:
    """How many this call marked. A pick-up or cancel at the same moment wins or loses on the status in the UPDATE."""
    async with sessions() as session:
        late = (await session.scalars(select(Reservation.id).where(
            Reservation.status == "CONFIRMED", Reservation.pickup_at < now - grace))).all()
    marked = 0
    for reservation_id in late:
        async with sessions() as session:
            result = await session.execute(update(Reservation).where(
                Reservation.id == reservation_id, Reservation.status == "CONFIRMED").values(status="NO_SHOW"))
            await session.commit()
        if result.rowcount != 1:
            continue
        marked += 1
        try:  # Design Doc 4.4: the status is committed first, then the hold is released
            await fleet.release_hold(reservation_id)
        except FleetError:
            # Not retried: the reservation is no longer CONFIRMED. The hold is an orphan, never a double booking.
            log.error("ReleaseHold failed for no-show reservation %s", reservation_id, exc_info=True)
    return marked


async def run_every_minute(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, clock, grace: timedelta) -> None:
    """The background job; cancelled when the service stops. One failed round does not end it."""
    while True:
        await asyncio.sleep(EVERY_SECONDS)
        try:
            marked = await mark_no_shows(sessions, fleet, clock(), grace)
            if marked:
                log.info("marked %d no-show reservation(s)", marked)
        except Exception:
            log.exception("the no-show job failed; next try in %d s", EVERY_SECONDS)
