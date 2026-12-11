import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from fleet_service.db import init_db, make_engine, make_session_factory
from fleet_service.holds import HoldOverlapError, VehicleNotFoundError, create_hold, release_hold
from fleet_service.models import VehicleHold

T0 = datetime(2030, 6, 1, 10, 0, tzinfo=timezone.utc)
H = timedelta(hours=1)


@pytest.fixture
async def db(tmp_path):
    url = f"sqlite+aiosqlite:///{(tmp_path / 'fleet.db').as_posix()}"
    engine = make_engine(url)
    await init_db(engine)
    yield url, make_session_factory(engine)
    await engine.dispose()


async def hold_count(sf) -> int:
    async with sf() as session:
        return await session.scalar(select(func.count()).select_from(VehicleHold))


@pytest.mark.parametrize(
    "start, end",
    [(T0, T0 + 4 * H), (T0 - H, T0 + H), (T0 + 3 * H, T0 + 5 * H), (T0 + H, T0 + 2 * H), (T0 - H, T0 + 5 * H)],
    ids=["identical", "overlap-start", "overlap-end", "inside", "contains"],
)
async def test_overlapping_hold_is_rejected(db, start, end):
    _, sf = db
    await create_hold(sf, 1, T0, T0 + 4 * H, "r1")
    with pytest.raises(HoldOverlapError):
        await create_hold(sf, 1, start, end, "r2")
    assert await hold_count(sf) == 1


async def test_back_to_back_is_not_an_overlap(db):
    _, sf = db
    await create_hold(sf, 1, T0, T0 + 4 * H, "r1")
    await create_hold(sf, 1, T0 + 4 * H, T0 + 8 * H, "r2")
    await create_hold(sf, 1, T0 - 2 * H, T0, "r3")
    assert await hold_count(sf) == 3


async def test_other_vehicle_is_unaffected(db):
    _, sf = db
    await create_hold(sf, 1, T0, T0 + 4 * H, "r1")
    await create_hold(sf, 2, T0, T0 + 4 * H, "r2")
    assert await hold_count(sf) == 2


async def test_unknown_vehicle(db):
    _, sf = db
    with pytest.raises(VehicleNotFoundError):
        await create_hold(sf, 9999, T0, T0 + H, "r1")


async def test_empty_window_is_rejected(db):
    _, sf = db
    with pytest.raises(ValueError):
        await create_hold(sf, 1, T0, T0, "r1")


async def test_same_reservation_twice_is_idempotent(db):
    _, sf = db
    await create_hold(sf, 1, T0, T0 + H, "r1")
    # the same instant written with another offset is the same argument
    await create_hold(sf, 1, T0.astimezone(timezone(timedelta(hours=5))), T0 + H, "r1")
    assert await hold_count(sf) == 1


async def test_same_reservation_other_window_is_rejected(db):
    _, sf = db
    await create_hold(sf, 1, T0, T0 + H, "r1")
    with pytest.raises(HoldOverlapError):
        await create_hold(sf, 1, T0 + 5 * H, T0 + 6 * H, "r1")


async def test_release_frees_the_window_and_is_idempotent(db):
    _, sf = db
    await create_hold(sf, 1, T0, T0 + H, "r1")
    await release_hold(sf, "r1")
    await release_hold(sf, "r1")
    await release_hold(sf, "never-existed")
    await create_hold(sf, 1, T0, T0 + H, "r2")
    assert await hold_count(sf) == 1


async def test_two_replicas_racing_get_exactly_one_hold(db):
    url, _ = db
    # two independent engines on one file = two fleet-service replicas
    engines = [make_engine(url), make_engine(url)]
    factories = [make_session_factory(e) for e in engines]

    async def attempt(sf, n: int) -> bool:
        try:
            await create_hold(sf, 3, T0 + n * timedelta(minutes=1), T0 + 2 * H, f"race-{n}")
            return True
        except HoldOverlapError:
            return False

    results = await asyncio.gather(*(attempt(factories[n % 2], n) for n in range(20)))
    assert sum(results) == 1
    assert await hold_count(factories[0]) == 1
    for e in engines:
        await e.dispose()
