"""P6-F9-T1: the hourly clean-up, on a real fleet."""
import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from booking_service import orphans, pending
from booking_service.db import init_db, make_engine, make_session_factory
from booking_service.fleet_client import FleetClient, FleetUnreachableError, VehicleUnavailableError
from booking_service.models import Reservation
from fleet_service import holds

DAY = timedelta(days=1)
START = datetime(2040, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
async def sessions(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'booking.db').as_posix()}")
    await init_db(engine)
    yield make_session_factory(engine)
    await engine.dispose()


@pytest.fixture
async def fleet(fleet_channel, monkeypatch):
    monkeypatch.setattr(holds, "HOLDS_PER_PAGE", 2)  # several pages with a handful of holds
    return FleetClient(fleet_channel)


async def reserve(sessions, key: str, status: str, hold_key: str | None = None) -> None:
    async with sessions() as session:
        session.add(Reservation(id=key, confirmation_code=f"SQ-{key}", vehicle_id="1", customer_id="7", pickup_at=START, return_at=START + DAY,
                                status=status, days=1, daily_rate_cents=1, subtotal_cents=1, tax_cents=0, total_cents=1, created_at=START, hold_key=hold_key))
        await session.commit()


async def left(fleet) -> set[str]:
    """The keys of all holds, by the same list without an age limit."""
    keys, page = [], ""
    while True:
        more, page = await fleet.list_reservation_holds(datetime.now(timezone.utc) + DAY, page)
        keys += more
        if not page:
            return set(keys)


def in_minutes(n: int) -> datetime:
    return datetime.now(timezone.utc) + timedelta(minutes=n)


async def test_only_old_holds_without_a_live_reservation_go(sessions, fleet, tmp_path):
    keys = ["confirmed", "active", "cancelled", "completed", "no-show", "nobody", "changed", "changed#new", "changed#lost"]
    for day, key in enumerate(keys):
        await fleet.create_hold("1", START + day * DAY, START + (day + 1) * DAY, key)
    for key, status in (("confirmed", "CONFIRMED"), ("active", "ACTIVE"), ("cancelled", "CANCELLED"), ("completed", "COMPLETED"), ("no-show", "NO_SHOW")):
        await reserve(sessions, key, status)
    await reserve(sessions, "changed", "CONFIRMED", "changed#new")
    with sqlite3.connect(tmp_path / "fleet.db") as c:
        c.execute("INSERT INTO vehicle_holds (vehicle_id, start_at, end_at, reservation_id, kind) "
                  "VALUES (2, '2040-01-01 00:00:00.000000', '2040-01-02 00:00:00.000000', 'maintenance:x', 'MAINTENANCE')")
        c.execute("UPDATE vehicle_holds SET created_at = NULL WHERE reservation_id = 'nobody'")  # from before P6

    assert await orphans.release_orphans(sessions, fleet, in_minutes(9)) == 1, "of unknown age counts as old; the others are too young"
    assert await left(fleet) == set(keys) - {"nobody"}
    assert await orphans.release_orphans(sessions, fleet, in_minutes(11)) == 5
    assert await left(fleet) == {"confirmed", "active", "changed#new"}
    assert await orphans.release_orphans(sessions, fleet, in_minutes(11)) == 0
    with pytest.raises(VehicleUnavailableError):
        await fleet.create_hold("2", START, START + DAY, "x")  # the maintenance is still there


async def test_a_round_has_a_time_limit(sessions, fleet, monkeypatch):
    await fleet.create_hold("1", START, START + DAY, "nobody")
    monkeypatch.setattr(orphans, "ROUND_SECONDS", 0)
    assert await orphans.release_orphans(sessions, fleet, in_minutes(11)) == 0


async def test_a_failed_round_is_logged_and_the_next_one_works(sessions, fleet, payments, monkeypatch, caplog):
    await fleet.create_hold("1", START, START + DAY, "nobody")
    monkeypatch.setattr(orphans, "EVERY_SECONDS", 0.01)
    real, stop, asked = fleet.list_reservation_holds, asyncio.Event(), []

    async def down_once(*args):
        asked.append(args)
        if len(asked) == 1:
            raise FleetUnreachableError("ListReservationHolds failed: UNAVAILABLE")
        return await real(*args)

    monkeypatch.setattr(fleet, "list_reservation_holds", down_once)
    job = asyncio.create_task(orphans.run_every_hour(sessions, fleet, payments, lambda: in_minutes(11), stop))
    for _ in range(200):
        await asyncio.sleep(0.02)
        if len(asked) >= 3:  # the failed round, the one that worked, and the next
            break
    stop.set()
    await asyncio.wait_for(job, 5)
    assert [r.levelname for r in caplog.records if "clean-up failed" in r.getMessage()] == ["ERROR"]
    monkeypatch.undo()
    assert await left(fleet) == set()


async def test_a_stop_ends_the_round_after_the_call_it_is_at(sessions, fleet, monkeypatch):
    """The stop waits for the job, so a long round must not go on to its time limit."""
    for day in range(3):
        await fleet.create_hold("1", START + day * DAY, START + (day + 1) * DAY, f"nobody-{day}")
    monkeypatch.setattr(orphans, "EVERY_SECONDS", 0.01)
    real, stop = fleet.release_hold, asyncio.Event()

    async def stopped_meanwhile(*args):
        stop.set()
        await real(*args)

    monkeypatch.setattr(fleet, "release_hold", stopped_meanwhile)
    # payments None: the authorizations are not asked for after the stop
    await asyncio.wait_for(orphans.run_every_hour(sessions, fleet, None, lambda: in_minutes(11), stop), 5)
    assert len(await left(fleet)) == 2


async def test_a_stop_ends_the_pending_round_after_the_reservation_it_is_at(sessions, monkeypatch):
    async with sessions() as session:
        session.add_all(Reservation(
            id=f"late-{i}", confirmation_code=f"SQ-L{i}", vehicle_id="1", customer_id="7", pickup_at=START, return_at=START + DAY, status="NO_SHOW",
            days=1, daily_rate_cents=1, subtotal_cents=1, tax_cents=0, total_cents=1, created_at=START, authorization_key=f"late-{i}:auth:1",
            payment_pending=True) for i in range(3))
        await session.commit()
    monkeypatch.setattr(pending, "EVERY_SECONDS", 0.01)
    stop, voided = asyncio.Event(), []

    class Payments:
        async def void(self, key, *_):
            stop.set()
            voided.append(key)

    await asyncio.wait_for(pending.run_every_minute(sessions, None, Payments(), stop), 5)
    assert voided == ["late-0:auth:1"]
    async with sessions() as session:
        left_over = (await session.scalars(select(Reservation.id).where(Reservation.payment_pending).order_by(Reservation.id))).all()
    assert left_over == ["late-1", "late-2"]  # the next start goes on with them


async def test_reservations_after_ones_that_keep_timing_out_are_settled_too(sessions, monkeypatch):
    """PR #14 finding 1: twelve voids that time out ahead of two that would work; a round has time for about four."""
    async with sessions() as session:
        session.add_all(Reservation(
            id=key, confirmation_code=f"SQ-{key}", vehicle_id="1", customer_id="7", pickup_at=START, return_at=START + DAY, status="CANCELLED",
            days=1, daily_rate_cents=1, subtotal_cents=1, tax_cents=0, total_cents=1, created_at=START, authorization_key=f"{key}:auth:1",
            payment_pending=True) for key in [f"a-{i:02}" for i in range(12)] + ["b-0", "b-1"])
        await session.commit()
    monkeypatch.setattr(pending, "ROUND_SECONDS", 0.2)

    class Payments:
        async def void(self, key, *_):
            if key.startswith("a-"):
                await asyncio.sleep(0.05)
                raise pending.PaymentUnreachableError("Void failed: DEADLINE_EXCEEDED")

    place = pending.Place()
    for _ in range(5):
        await pending.settle_all(sessions, None, Payments(), place=place)
    async with sessions() as session:
        waiting = set((await session.scalars(select(Reservation.id).where(Reservation.payment_pending))).all())
    assert "b-0" not in waiting and "b-1" not in waiting and len(waiting) == 12
