"""P6: what an Admin changes, below the API. The API rules are in tests/acceptance/P6."""
from datetime import datetime, timedelta, timezone

import pytest
from graphql import GraphQLError
from sqlalchemy import select

from fleet_service import catalogue, holds
from fleet_service.db import init_db, make_engine, make_session_factory
from fleet_service.models import Location, Vehicle, VehicleHold

NOW = datetime(2030, 6, 1, 10, tzinfo=timezone.utc)
DAY = timedelta(days=1)
VALUES = {"make": "Toyota", "model": "Camry", "year": 2024, "seats": 5, "daily_rate_cents": 5200}


@pytest.fixture
async def sf(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'fleet.db').as_posix()}")
    await init_db(engine)
    yield make_session_factory(engine)
    await engine.dispose()


async def stored(sf, vehicle_id: int) -> Vehicle:
    async with sf() as session:
        return await session.get(Vehicle, vehicle_id)


async def code_of(call) -> str:
    with pytest.raises(GraphQLError) as e:
        await call
    return e.value.extensions["code"]


async def test_a_new_vehicle_gets_the_next_id(sf):
    assert await catalogue.add_vehicle(sf, VALUES, "SUV", "MANUAL", "4") == 21
    row = await stored(sf, 21)
    assert (row.vehicle_class, row.transmission, row.location_id, row.retired_at) == ("SUV", "MANUAL", 4, None)


async def test_only_a_reservation_that_is_not_over_fixes_class_and_location(sf):
    await holds.create_hold(sf, 2, NOW - 3 * DAY, NOW, "over")
    move = lambda: catalogue.update_vehicle(sf, "2", VALUES, "SUV", "AUTOMATIC", "3", NOW)  # noqa: E731
    await holds.create_hold(sf, 2, NOW, NOW + DAY, "running")
    assert await code_of(move()) == "VEHICLE_HAS_BOOKINGS"
    assert (await stored(sf, 2)).location_id == 1
    await holds.release_hold(sf, "running")
    assert await move() == 2
    assert ((await stored(sf, 2)).vehicle_class, (await stored(sf, 2)).location_id) == ("SUV", 3)


async def test_a_retired_vehicle_takes_no_new_hold_but_a_retry_is_answered(sf):
    await holds.create_hold(sf, 1, NOW, NOW + DAY, "r1")
    await catalogue.set_retired(sf, "1", NOW)
    await holds.create_hold(sf, 1, NOW, NOW + DAY, "r1")  # booking repeats a call whose answer was lost
    with pytest.raises(holds.NotAllowedError):
        await holds.create_hold(sf, 1, NOW + DAY, NOW + 2 * DAY, "r2")
    await catalogue.set_retired(sf, "1", NOW + DAY)
    assert (await stored(sf, 1)).retired_at == NOW, "the first time is kept"
    await catalogue.set_retired(sf, "1", None)
    await holds.create_hold(sf, 1, NOW + DAY, NOW + 2 * DAY, "r2")


async def test_a_location_code_that_is_taken_changes_nothing(sf):
    waco = {"code": "ACT", "name": "Waco", "city": "Waco", "state": "TX", "opening_hours": None}
    new = await catalogue.save_location(sf, None, waco)
    assert new.id == 5
    assert await code_of(catalogue.save_location(sf, None, waco)) == "LOCATION_CODE_TAKEN"
    assert await code_of(catalogue.save_location(sf, "5", {**waco, "code": "DFW", "name": "X"})) == "LOCATION_CODE_TAKEN"
    assert await code_of(catalogue.save_location(sf, "6", waco)) == "LOCATION_NOT_FOUND"
    async with sf() as session:
        assert (await session.get(Location, 5)).name == "Waco" and await session.get(Location, 6) is None
    assert (await catalogue.save_location(sf, "5", {**waco, "opening_hours": "Daily"})).opening_hours == "Daily", "its own code is no conflict"


async def test_maintenance_is_a_hold_that_only_end_maintenance_removes(sf):
    m = await holds.add_maintenance(sf, 1, NOW, NOW + DAY)
    with pytest.raises(holds.HoldOverlapError):
        await holds.create_hold(sf, 1, NOW, NOW + DAY, "r1")
    async with sf() as session:
        key = await session.scalar(select(VehicleHold.reservation_id))
    await holds.release_hold(sf, key)
    with pytest.raises(holds.HoldOverlapError):
        await holds.create_hold(sf, 1, NOW, NOW + DAY, "r1")
    assert await holds.end_maintenance(sf, m) is True and await holds.end_maintenance(sf, m) is False
    await holds.create_hold(sf, 1, NOW, NOW + DAY, "r1")
    async with sf() as session:
        booked = await session.scalar(select(VehicleHold.id).where(VehicleHold.reservation_id == "r1"))
    assert await holds.end_maintenance(sf, booked) is False, "a reservation's hold is not maintenance"


async def test_the_id_of_an_ended_maintenance_never_ends_another(sf):
    """Review PR #13, finding 1: SQLite gives the highest row id out again."""
    old = await holds.add_maintenance(sf, 1, NOW, NOW + DAY)
    assert await holds.end_maintenance(sf, old)
    new = await holds.add_maintenance(sf, 1, NOW, NOW + DAY)
    assert new != old and await holds.end_maintenance(sf, old) is False
    with pytest.raises(holds.HoldOverlapError):
        await holds.create_hold(sf, 1, NOW, NOW + DAY, "r1")
    for other in (0, 2**60, 2**63 - 1):
        assert await holds.end_maintenance(sf, other) is False
    assert await holds.end_maintenance(sf, new)


async def test_the_conflict_lists_the_codes_by_start_and_the_key_of_an_old_hold(sf):
    await holds.create_hold(sf, 1, NOW + 4 * DAY, NOW + 5 * DAY, "late", "SQ-LATE")
    await holds.create_hold(sf, 1, NOW, NOW + DAY, "early", "SQ-FIRST")
    await holds.create_hold(sf, 1, NOW, NOW + DAY, "early", "SQ-AGAIN")  # drawn again by booking
    await holds.create_hold(sf, 1, NOW + 2 * DAY, NOW + 3 * DAY, "from-before-p6")
    with pytest.raises(holds.MaintenanceConflictError) as e:
        await holds.add_maintenance(sf, 1, NOW, NOW + 9 * DAY)
    assert e.value.codes == ["SQ-AGAIN", "from-before-p6", "SQ-LATE"]
    await holds.add_maintenance(sf, 1, NOW + DAY, NOW + 2 * DAY)  # touching is no conflict
    with pytest.raises(holds.MaintenanceConflictError) as e:
        await holds.add_maintenance(sf, 1, NOW + DAY, NOW + 2 * DAY)
    assert e.value.codes == []


async def test_the_company_fleet_operations_leave_host_vehicles_and_their_places_alone(sf):
    """PR #15 round 2 finding 2: an Admin cannot move a host vehicle to a branch, nor a company vehicle to a host's place. Retiring
    a host vehicle stays an Admin's right (fleet.graphqls)."""
    place = {"city": "Plano", "state": "TX", "address": "1200 Main St"}
    host = await catalogue.list_host_vehicle(sf, "7", VALUES, "COMPACT", "AUTOMATIC", place, True)
    private = str((await stored(sf, host)).location_id)
    assert await code_of(catalogue.update_vehicle(sf, str(host), VALUES, "COMPACT", "AUTOMATIC", "1", NOW)) == "VEHICLE_NOT_FOUND"
    assert await code_of(catalogue.update_vehicle(sf, "2", VALUES, "SUV", "AUTOMATIC", private, NOW)) == "INVALID_VEHICLE"
    assert await code_of(catalogue.add_vehicle(sf, VALUES, "SUV", "MANUAL", private)) == "INVALID_VEHICLE"
    assert ((await stored(sf, host)).location_id, (await stored(sf, 2)).location_id) == (int(private), 1)
    assert await catalogue.set_retired(sf, str(host), NOW) == host
