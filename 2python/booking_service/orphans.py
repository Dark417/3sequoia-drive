"""The hourly clean-up (P6, card D8): release the holds in fleet that no live reservation relies on.

booking writes the hold before the row and releases it after the row (Design Doc 4.4), so a stop in between leaves a hold too
many. Maintenance is never in the list fleet gives.
"""
import asyncio
import contextlib
import logging
import time
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from booking_service.fleet_client import FleetClient
from booking_service.models import Reservation

log = logging.getLogger(__name__)

EVERY_SECONDS = 3600
OLDER_THAN = timedelta(minutes=10)  # far more than any booking or change takes between the hold and the row
ROUND_SECONDS = 60  # what is left then waits for the next hour
CALL_SECONDS = 3
LIVE = ("CONFIRMED", "ACTIVE")  # and, until fleet knows, a one-way rental that is back: its hold says where the vehicle belongs (P7)


async def release_orphans(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, now: datetime) -> int:
    """How many were released. FleetError ends the round; releasing is idempotent, so the next one starts again."""
    stop_at = time.monotonic() + ROUND_SECONDS
    released, page = 0, ""
    while True:
        # fleet first, then our own rows: a hold in this list is old, so its reservation is written, or never will be
        holds, page = await fleet.list_reservation_holds(now - OLDER_THAN, page, CALL_SECONDS)
        async with sessions() as session:
            rows = (await session.scalars(select(Reservation).where(
                Reservation.id.in_({h.partition("#")[0] for h in holds}), or_(Reservation.status.in_(LIVE), Reservation.move_pending)))).all()
        live = {r.hold for r in rows}
        for hold in holds:
            if hold in live:
                continue
            if time.monotonic() >= stop_at:
                return released
            await fleet.release_hold(hold, CALL_SECONDS)
            released += 1
        if not page or time.monotonic() >= stop_at:
            return released


async def run_every_hour(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, clock, stop: asyncio.Event) -> None:
    """Until `stop` is set; a round that has begun is finished first. One failed round does not end it."""
    while True:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), EVERY_SECONDS)
        if stop.is_set():
            return
        try:
            released = await release_orphans(sessions, fleet, clock())
            if released:
                log.info("released %d orphan hold(s)", released)
        except Exception:
            log.exception("the orphan clean-up failed; next try in %d s", EVERY_SECONDS)
