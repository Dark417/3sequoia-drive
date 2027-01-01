"""P8-F1-T4: on Postgres, writers at the same moment get the answers they get on SQLite, where only one writes at a time.

Needs PG_URL and a JDK, as test_migrations.py."""
import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from test_migrations import PG_URL, _ask, migrate

from fleet_service import db as fleet_db
from fleet_service import catalogue, holds
from fleet_service.models import ClassRate, Location, Vehicle, VehicleHold
from payment_service import db as payment_db
from payment_service import ledger
from sequoia_common import lock_wait

NOW = datetime(2040, 1, 1, tzinfo=timezone.utc)
DAY = timedelta(days=1)
ROUNDS = 5


@asynccontextmanager
async def sessions_of(service: str, module):
    name = f"locks_{service}_{uuid.uuid4().hex[:8]}"
    url = urlunsplit(urlsplit(PG_URL)._replace(path="/" + name))
    await _ask(PG_URL, f"CREATE DATABASE {name}")
    try:
        await asyncio.to_thread(migrate, service, url)
        engine = module.make_engine(url.replace("postgresql://", "postgresql+asyncpg://", 1))
        await module.init_db(engine)
        yield module.make_session_factory(engine)
        await engine.dispose()
    finally:
        await _ask(PG_URL, f"DROP DATABASE {name} WITH (FORCE)")


def at_once(calls):
    return asyncio.gather(*calls, return_exceptions=True)


async def test_fleet_writers_at_the_same_moment():
    async with sessions_of("fleet", fleet_db) as sessions:
        async with sessions() as s:
            car = await s.scalar(select(Vehicle).where(Vehicle.owner_id.is_(None)).order_by(Vehicle.id))
            car.owner_id = "host"
            other = await s.scalar(select(Vehicle).where(Vehicle.owner_id.is_(None), Vehicle.id != car.id).order_by(Vehicle.id))
            await s.commit()
        for i in range(ROUNDS):
            day = NOW + i * 10 * DAY
            # one key, sent again at the same moment: every caller hears success
            assert await at_once(holds.create_hold(sessions, car.id, day, day + DAY, f"r{i}") for _ in range(10)) == [None] * 10
            offers = await at_once(holds.create_class_hold(sessions, other.location_id, other.vehicle_class, day, day + DAY, f"c{i}") for _ in range(10))
            assert isinstance(offers[0], holds.ClassOffer) and offers == [offers[0]] * 10
            # two date changes of one order: the constraint lets both in, the lock only one
            changes = await at_once(holds.create_hold(sessions, car.id, day + DAY, day + 2 * DAY, f"r{i}#{k}", replaces=f"r{i}") for k in range(5))
            assert sorted(type(c).__name__ for c in changes) == ["HoldOverlapError"] * 4 + ["NoneType"]
            # the same day blocked twice, then a block against a booking
            assert await at_once(holds.block_days(sessions, car.id, "host", [day + 3 * DAY]) for _ in range(5)) == [None] * 5
            both = await at_once([holds.block_days(sessions, car.id, "host", [day + 5 * DAY]),
                                  holds.create_hold(sessions, car.id, day + 5 * DAY, day + 6 * DAY, f"b{i}")])
            assert both.count(None) == 1 and isinstance(next(b for b in both if b), (holds.DaysBookedError, holds.HoldOverlapError))
        async with sessions() as s:
            assert len((await s.scalars(select(VehicleHold).where(VehicleHold.reservation_id.startswith("c")))).all()) == ROUNDS


async def test_catalogue_writers_at_the_same_moment():
    async with sessions_of("fleet", fleet_db) as sessions:
        async with sessions() as s:
            here, there = (await s.scalars(select(Location).order_by(Location.id).limit(2))).all()
            cars = (await s.scalars(select(Vehicle).where(Vehicle.location_id == here.id, Vehicle.owner_id.is_(None)).order_by(Vehicle.id).limit(ROUNDS))).all()
        assert len(cars) == ROUNDS
        for i, car in enumerate(cars):
            # the vehicle moves while it is booked where it was: one of the two is refused, as when one writes at a time
            columns = {"make": car.make, "model": car.model, "year": car.year, "seats": car.seats, "daily_rate_cents": car.daily_rate_cents}
            both = await at_once([
                catalogue.update_vehicle(sessions, str(car.id), columns, car.vehicle_class, car.transmission, str(there.id), NOW),
                holds.create_hold(sessions, car.id, NOW + DAY, NOW + 2 * DAY, f"m{i}", location_id=here.id)])
            assert sum(b is None or isinstance(b, int) for b in both) == 1, both
            # one rate set twice at the same moment: both hear success
            assert [type(r) for r in await at_once(catalogue.set_rate(sessions, str(here.id), "SUV", 5000 + k) for k in range(5))] == [Location] * 5
        async with sessions() as s:
            assert len((await s.scalars(select(ClassRate).where(ClassRate.location_id == here.id, ClassRate.vehicle_class == "SUV"))).all()) == 1


async def test_a_writer_gives_up_after_the_lock_wait(monkeypatch):
    monkeypatch.setattr(lock_wait, "LOCK_WAIT_MILLISECONDS", 300)
    async with sessions_of("fleet", fleet_db) as sessions:
        async with sessions() as holder:
            car = await holder.scalar(select(Vehicle).order_by(Vehicle.id).with_for_update())  # and keeps its transaction open
            async with asyncio.timeout(5):
                refused = (await at_once([holds.create_hold(sessions, car.id, NOW, NOW + DAY, "w")]))[0]
            assert isinstance(refused, DBAPIError) and refused.orig.sqlstate == "55P03", refused  # lock_not_available


async def test_ledger_writers_at_the_same_moment():
    async with sessions_of("payment", payment_db) as sessions:
        for i in range(ROUNDS):
            key = f"k{i}"
            assert await at_once(ledger.authorize(sessions, key, "r", 100, False, NOW) for _ in range(10)) == [True] * 10
            ends = await at_once([ledger.capture(sessions, f"{key}:cap", "r", key, 150, NOW), ledger.void(sessions, key, "r", NOW)])
            assert sum(isinstance(e, ledger.NotPossibleError) for e in ends) == 1, ends
            # a caller key that is another call's derived key
            clash = await at_once([ledger.capture(sessions, f"x{i}", "r", None, 50, NOW), ledger.authorize(sessions, f"x{i}:charge", "r", 50, False, NOW)])
            assert sum(isinstance(c, ledger.KeyReusedError) for c in clash) == 1, clash
