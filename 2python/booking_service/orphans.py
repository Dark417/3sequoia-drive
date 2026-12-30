"""The hourly clean-up (P6, card D8): release the holds in fleet that no live reservation relies on, and give back the authorizations
in payment that none relies on (P7).

booking writes the hold before the row and releases it after the row (Design Doc 4.4), so a stop in between leaves a hold too
many. Maintenance is never in the list fleet gives.
"""
import asyncio
import contextlib
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from booking_service.fleet_client import FleetClient
from booking_service.models import Reservation
from booking_service.payment_client import PaymentClient

log = logging.getLogger(__name__)

EVERY_SECONDS = 3600
OLDER_THAN = timedelta(minutes=10)  # far more than any booking or change takes between the hold and the row
ROUND_SECONDS = 60  # what is left then waits for the next hour
CALL_SECONDS = 3
# P9: a request (PENDING) holds the vehicle, too. And, until fleet knows, a one-way rental that is back: its hold says where the vehicle belongs (P7)
LIVE = ("CONFIRMED", "ACTIVE", "PENDING")


def _over(stop_at: float, stop: asyncio.Event | None) -> bool:
    return time.monotonic() >= stop_at or (stop is not None and stop.is_set())


async def release_orphans(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, now: datetime, stop: asyncio.Event | None = None) -> int:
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
            if _over(stop_at, stop):
                return released
            await fleet.release_hold(hold, CALL_SECONDS)
            released += 1
        if not page or _over(stop_at, stop):
            return released


@dataclass
class Page:
    """Where the next round of void_orphans begins: the page it was at when the last one stopped, "" after the end (PR #14 round 7).
    Without it, the authorizations still in use at the start of the list used up every round, and the orphans after them stayed."""
    token: str = ""


async def void_orphans(sessions: async_sessionmaker[AsyncSession], payments: PaymentClient, now: datetime, stop: asyncio.Event | None = None,
                       place: Page | None = None) -> int:
    """How many were given back. As release_orphans; PaymentError ends the round. With `place`, the round begins where the last one
    stopped; without it, at the start."""
    stop_at = time.monotonic() + ROUND_SECONDS
    place = place if place is not None else Page()
    voided, page = 0, place.token
    while True:
        # payment first, then our own rows, for the same reason as above
        place.token = page  # a stop inside this page lists it again: what was given back is no longer in it
        found, page = await payments.open_authorizations(now - OLDER_THAN, page, CALL_SECONDS)
        async with sessions() as session:
            relied_on = set(await session.scalars(select(Reservation.authorization_key).where(
                Reservation.id.in_({reservation_id for _, reservation_id in found}),
                or_(Reservation.status.in_(LIVE), Reservation.payment_pending))))  # pending: pending.py captures it, or gives it back
        for key, reservation_id in found:
            if key in relied_on:
                continue
            if _over(stop_at, stop):
                return voided
            await payments.void(key, reservation_id, CALL_SECONDS)
            voided += 1
        place.token = page  # "" after the end: the next round starts again from the beginning
        if not page or _over(stop_at, stop):
            return voided


async def run_every_hour(sessions: async_sessionmaker[AsyncSession], fleet: FleetClient, payments: PaymentClient, clock, stop: asyncio.Event) -> None:
    """Until `stop` is set; a round that has begun ends after the call it is at. One failed round does not end it."""
    place = Page()

    async def void(sessions, payments, now, stop):
        return await void_orphans(sessions, payments, now, stop, place)

    while True:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), EVERY_SECONDS)
        if stop.is_set():
            return
        for what, clean_up, service in (("hold", release_orphans, fleet), ("authorization", void, payments)):  # one can be down, the other not
            if stop.is_set():
                return
            try:
                done = await clean_up(sessions, service, clock(), stop)
                if done:
                    log.info("released %d orphan %s(s)", done, what)
            except Exception:
                log.exception("the orphan clean-up failed (%ss); next try in %d s", what, EVERY_SECONDS)
