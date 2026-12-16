"""P6-F6-T1: after a stop at any step of a date change there may be one hold too many, never one too few."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from booking_service import changes
from booking_service.db import init_db, make_engine, make_session_factory
from booking_service.fleet_client import FleetClient, FleetError, FleetUnreachableError, HoldNotAllowedError, VehicleUnavailableError
from booking_service.models import Reservation
from booking_service.no_show import mark_no_shows

T0 = datetime(2030, 6, 1, 10, tzinfo=timezone.utc)
DAY = timedelta(days=1)
LATER = 10**9  # time.monotonic() never gets there


class Fleet(FleetClient):
    """The real client on a real fleet; `fail` makes one call write and then lose its answer, or not write at all."""

    def __init__(self, channel):
        super().__init__(channel)
        self.fail: str | None = None
        self.released: list[str] = []

    async def create_hold(self, *args, **more):
        if self.fail == "create refused":
            raise FleetError("CreateHold failed: INTERNAL")
        await super().create_hold(*args, **more)
        if self.fail == "create without an answer":
            self.fail = None
            raise FleetUnreachableError("CreateHold failed: DEADLINE_EXCEEDED")

    async def release_hold(self, hold, *timeout):
        if self.fail == "release":
            raise FleetUnreachableError("ReleaseHold failed: UNAVAILABLE")
        self.released.append(hold)
        await super().release_hold(hold, *timeout)

    async def is_free(self, start: datetime, end: datetime) -> bool:
        """By trying: a probe hold of vehicle 1 that is released at once."""
        try:
            await super().create_hold("1", start, end, "probe")
        except VehicleUnavailableError:
            return False
        await super().release_hold("probe")
        return True


@pytest.fixture
async def sessions(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'booking.db').as_posix()}")
    await init_db(engine)
    yield make_session_factory(engine)
    await engine.dispose()


@pytest.fixture
async def fleet(fleet_channel):
    return Fleet(fleet_channel)


@pytest.fixture
async def booked(sessions, fleet) -> Reservation:
    """Vehicle 1 from T0 for two days."""
    row = Reservation(id="r1", confirmation_code="SQ-ONE", vehicle_id="1", customer_id="7", pickup_at=T0, return_at=T0 + 2 * DAY, status="CONFIRMED",
                      days=2, daily_rate_cents=4200, subtotal_cents=8400, tax_cents=693, total_cents=9093, created_at=T0 - DAY)
    await fleet.create_hold("1", row.pickup_at, row.return_at, row.id)
    async with sessions() as session:
        session.add(row)
        await session.commit()
    return row


async def stored(sessions) -> Reservation:
    async with sessions() as session:
        return await session.scalar(select(Reservation))


def move(sessions, fleet, row, first: int, last: int, commit_by=LATER, vehicle="1"):
    start, end = T0 + first * DAY, T0 + last * DAY
    return changes.replace_hold(sessions, fleet, row, vehicle, start, end, LATER, commit_by, pickup_at=start, return_at=end)


async def test_a_change_moves_the_hold(sessions, fleet, booked):
    changed = await move(sessions, fleet, booked, 1, 4)
    assert (changed.pickup_at, changed.return_at) == (T0 + DAY, T0 + 4 * DAY)
    assert changed.hold.startswith("r1#") and fleet.released == ["r1"]
    assert await fleet.is_free(T0, T0 + DAY) and not await fleet.is_free(T0 + 3 * DAY, T0 + 4 * DAY)


async def test_step_1_fails_or_loses_its_answer(sessions, fleet, booked):
    for fail, error in (("create refused", FleetError), ("create without an answer", FleetUnreachableError)):
        fleet.fail = fail
        with pytest.raises(error):
            await move(sessions, fleet, booked, 3, 5)
        fleet.fail = None
        assert (await stored(sessions)).pickup_at == T0 and (await stored(sessions)).hold_key is None
        assert not await fleet.is_free(T0, T0 + 2 * DAY) and await fleet.is_free(T0 + 3 * DAY, T0 + 5 * DAY)


async def test_step_2_changes_no_row_or_is_too_late(sessions, fleet, booked):
    with pytest.raises(TimeoutError):
        await move(sessions, fleet, booked, 3, 5, commit_by=0)
    assert (await stored(sessions)).pickup_at == T0
    async with sessions() as session:
        (await session.scalar(select(Reservation))).status = "ACTIVE"  # handed over at the same moment
        await session.commit()
    assert await move(sessions, fleet, booked, 3, 5) is None
    assert not await fleet.is_free(T0, T0 + 2 * DAY) and await fleet.is_free(T0 + 3 * DAY, T0 + 5 * DAY)


async def test_step_3_fails_and_leaves_one_hold_too_many(sessions, fleet, booked):
    fleet.fail = "release"
    assert (await move(sessions, fleet, booked, 3, 5)).pickup_at == T0 + 3 * DAY
    fleet.fail = None
    assert not await fleet.is_free(T0, T0 + DAY), "the orphan, until the clean-up"
    assert not await fleet.is_free(T0 + 3 * DAY, T0 + 4 * DAY)


async def test_a_second_change_from_an_old_read_loses(sessions, fleet, booked):
    """Two requests read the same row; the one that comes second must not take away the hold of the first."""
    await move(sessions, fleet, booked, 3, 5)
    with pytest.raises(HoldNotAllowedError):  # the hold it wants to replace is gone
        await move(sessions, fleet, booked, 6, 7)
    assert (await stored(sessions)).pickup_at == T0 + 3 * DAY
    assert not await fleet.is_free(T0 + 3 * DAY, T0 + 4 * DAY) and await fleet.is_free(T0 + 6 * DAY, T0 + 7 * DAY)


async def test_a_no_show_releases_the_hold_of_the_new_dates(sessions, fleet, booked, payments):
    changed = await move(sessions, fleet, booked, 3, 5)
    assert await mark_no_shows(sessions, fleet, payments, T0 + 5 * DAY, DAY) == 1
    assert fleet.released == ["r1", changed.hold]
    assert await fleet.is_free(T0, T0 + 9 * DAY)


async def test_only_a_vehicle_of_the_same_class_and_location_takes_the_place(fleet, booked):
    """Vehicle 1 is a COMPACT at location 1; 12 is a COMPACT at 3, and 2 a MIDSIZE at 1."""
    for other in ("2", "12"):
        with pytest.raises(HoldNotAllowedError):
            await fleet.create_hold(other, T0, T0 + DAY, "r1#x", replaces="r1")
    with pytest.raises(HoldNotAllowedError):
        await fleet.create_hold("1", T0 + 5 * DAY, T0 + 6 * DAY, "r1#x", replaces="no such hold")
