"""P7-F4-T1: a one-way hold has no end until the vehicle has moved, and the move is never lost."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from booking_service import pending
from booking_service.db import init_db as init_booking_db
from booking_service.db import make_engine as make_booking_engine
from booking_service.fleet_client import FleetClient, FleetUnreachableError
from booking_service.models import Reservation
from booking_service.orphans import release_orphans
from fleet_service.db import init_db, make_engine, make_session_factory
from fleet_service.holds import HoldOverlapError, NotAllowedError, UnknownDropoffError, class_offer, create_hold, move_vehicle
from fleet_service.models import Vehicle, VehicleHold

T0 = datetime(2030, 6, 1, 10, tzinfo=timezone.utc)
DAY = timedelta(days=1)


@pytest.fixture
async def fleet_db(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'fleet-own.db').as_posix()}")
    await init_db(engine)
    yield make_session_factory(engine)
    await engine.dispose()


async def one_way(sf, first: int, last: int, key: str, to: int | None = 2):
    """Vehicle 1 is at location 1."""
    await create_hold(sf, 1, T0 + first * DAY, T0 + last * DAY, key, dropoff_location_id=to)


async def test_nothing_after_a_one_way_hold_until_the_vehicle_has_moved(fleet_db):
    await one_way(fleet_db, 4, 6, "r1")
    await one_way(fleet_db, 4, 6, "r1")  # the same again: no change
    for first, last, to in ((6, 7, None), (100, 101, None), (3, 5, None), (2, 3, 2)):
        with pytest.raises(HoldOverlapError):
            await one_way(fleet_db, first, last, "r2", to)
    await one_way(fleet_db, 2, 4, "before", 1)  # its own location: not one-way
    for _ in range(2):
        await move_vehicle(fleet_db, "r1")
    await move_vehicle(fleet_db, "nobody")
    await one_way(fleet_db, 6, 7, "r2", None)
    async with fleet_db() as session:
        assert (await session.get(Vehicle, 1)).location_id == 2
        assert (await session.scalars(select(VehicleHold.dropoff_location_id))).all() == [None] * 3
    with pytest.raises(HoldOverlapError):
        await one_way(fleet_db, 5, 6, "r3", None)  # the hold itself is still there


async def test_where_the_vehicle_is_and_goes_is_checked(fleet_db):
    with pytest.raises(UnknownDropoffError):
        await one_way(fleet_db, 0, 1, "r1", 99)
    with pytest.raises(NotAllowedError):
        await create_hold(fleet_db, 1, T0, T0 + DAY, "r1", location_id=2)


async def test_a_class_offer_for_one_way_skips_vehicles_that_are_needed_later(fleet_db):
    """The MIDSIZE at location 1 is vehicle 2."""
    await create_hold(fleet_db, 2, T0 + 8 * DAY, T0 + 9 * DAY, "later")
    async with fleet_db() as session:
        assert await class_offer(session, 1, "MIDSIZE", T0, T0 + DAY, 1) == await class_offer(session, 1, "MIDSIZE", T0, T0 + DAY)
        assert (await class_offer(session, 1, "MIDSIZE", T0, T0 + DAY)).vehicle_id == 2
        assert await class_offer(session, 1, "MIDSIZE", T0, T0 + DAY, 2) is None


class Fleet(FleetClient):
    down = True

    async def move_vehicle(self, *args):
        if self.down:
            raise FleetUnreachableError("MoveVehicle failed: UNAVAILABLE")
        await super().move_vehicle(*args)


async def test_a_move_that_got_lost_is_made_by_the_job_and_its_hold_is_no_orphan(tmp_path, fleet_channel, payments):
    engine = make_booking_engine(f"sqlite+aiosqlite:///{(tmp_path / 'booking.db').as_posix()}")
    await init_booking_db(engine)
    sessions, fleet = make_session_factory(engine), Fleet(fleet_channel)
    row = Reservation(id="r1", confirmation_code="SQ-ONE", vehicle_id="1", customer_id="7", pickup_at=T0, return_at=T0 + DAY, status="COMPLETED", days=1,
                      daily_rate_cents=4200, subtotal_cents=4200, tax_cents=347, total_cents=4547, created_at=T0, pickup_location_id="1",
                      dropoff_location_id="2", move_pending=True)
    await fleet.create_hold("1", T0, T0 + DAY, "r1", dropoff_location_id="2")
    async with sessions() as session:
        session.add(row)
        await session.commit()
    assert (await pending.settle(sessions, fleet, payments, row)).move_pending and await pending.settle_all(sessions, fleet, payments) == 0
    assert await release_orphans(sessions, fleet, datetime.now(timezone.utc) + DAY) == 0
    fleet.down = False
    assert await pending.settle_all(sessions, fleet, payments) == 1 and await pending.settle_all(sessions, fleet, payments) == 0
    assert (await fleet.get_vehicle("1")).location_id == "2"
    assert await release_orphans(sessions, fleet, datetime.now(timezone.utc) + DAY) == 0  # card P10-L1: the hold went with the move
    await fleet.create_hold("1", T0, T0 + DAY, "r2", location_id="2")  # free again at once, where it is now
    await engine.dispose()


async def test_an_early_one_way_pick_up_waits_for_the_bookings_before_it(tmp_path, fleet_channel):
    """Review PR #14 round 2, finding 1 (card PR14-R2-1 = A): vehicle 1 at location 1; "first" there from now to tomorrow, "away"
    one way to location 2 from the day after. Picking "away" up now would leave "first" without a car: VEHICLE_UNAVAILABLE.
    A round trip picked up early is not checked."""
    from booking_service import counter
    from booking_service.fleet_client import VehicleUnavailableError

    engine = make_booking_engine(f"sqlite+aiosqlite:///{(tmp_path / 'booking.db').as_posix()}")
    await init_booking_db(engine)
    sessions, fleet = make_session_factory(engine), FleetClient(fleet_channel)

    def row(key: str, code: str, first: int, to: str, status: str = "CONFIRMED") -> Reservation:
        return Reservation(id=key, confirmation_code=code, vehicle_id="1", customer_id="7", pickup_at=T0 + first * DAY, return_at=T0 + (first + 1) * DAY,
                           status=status, days=1, daily_rate_cents=4200, subtotal_cents=4200, tax_cents=347, total_cents=4547, created_at=T0,
                           pickup_location_id="1", dropoff_location_id=to)

    async with sessions() as session:  # "done" was returned early: its hold may stay, it needs the vehicle no more
        session.add_all([row("r0", "SQ-DONE", 0, "1", "COMPLETED"), row("r1", "SQ-FIRST", 0, "1"), row("r2", "SQ-AWAY", 2, "2"),
                         row("r3", "SQ-ROUND", 4, "1")])
        await session.commit()

    with pytest.raises(VehicleUnavailableError):
        await counter.pick_up(sessions, "SQ-AWAY", 100, 8, T0, fleet)
    async with sessions() as session:
        assert (await session.get(Reservation, "r2")).status == "CONFIRMED"
    async with sessions() as session:
        (await session.get(Reservation, "r1")).return_at = T0 + DAY / 2
        await session.commit()
    assert (await counter.pick_up(sessions, "SQ-AWAY", 100, 8, T0 + DAY / 2, fleet)).status == "ACTIVE"  # "first" is over by then
    async with sessions() as session:
        (await session.get(Reservation, "r2")).status = "COMPLETED"
        await session.commit()
    assert (await counter.pick_up(sessions, "SQ-ROUND", 100, 8, T0, fleet)).status == "ACTIVE"  # a round trip: not checked
    await engine.dispose()


async def test_a_private_pick_up_point_is_no_drop_off(tmp_path, fleet_channel):
    """PR #15 round 2 finding 1: a host's pick-up point (code "H-<id>") is not a branch, so no one-way rental ends there."""
    import grpc

    from fleet_service.models import Location
    from sequoia_proto.fleet.v1 import fleet_pb2, fleet_pb2_grpc

    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'fleet.db').as_posix()}")
    sf = make_session_factory(engine)
    async with sf() as session:
        place = Location(code="H-new", name="Plano", city="Plano", state="TX", airport_fee_cents=0)
        session.add(place)
        await session.flush()
        place.code = f"H-{place.id}"
        await session.commit()
        private = place.id
    with pytest.raises(UnknownDropoffError):
        await one_way(sf, 0, 1, "r1", private)
    async with sf() as session:
        with pytest.raises(UnknownDropoffError):
            await class_offer(session, 1, "MIDSIZE", T0, T0 + DAY, private)
    stub = fleet_pb2_grpc.FleetServiceStub(fleet_channel)
    with pytest.raises(grpc.aio.AioRpcError) as e:
        await stub.GetLocation(fleet_pb2.GetLocationRequest(location_id=str(private)))
    assert e.value.code() == grpc.StatusCode.NOT_FOUND
    await stub.GetLocation(fleet_pb2.GetLocationRequest(location_id="2"))  # a branch is there
    await engine.dispose()
