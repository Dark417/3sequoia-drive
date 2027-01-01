"""The only place that writes vehicle_holds (Design Doc 4.3, invariant I3)."""
import uuid
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fleet_service.db import begin_write
from fleet_service.models import Location, Vehicle, VehicleHold
from fleet_service.rates import class_daily_rate


class VehicleNotFoundError(Exception):
    pass


class MaintenanceConflictError(Exception):
    """P6. `codes`: the confirmation codes of the reservations in the way, by start; empty when it is only maintenance."""

    def __init__(self, codes: list[str]):
        super().__init__("the vehicle is taken during that window")
        self.codes = codes


class NotAllowedError(Exception):
    """P6: the vehicle is retired, or it cannot take the place of the hold named in `replaces`."""


class ClassOffer(NamedTuple):
    vehicle_id: int
    daily_rate_cents: int
    airport_fee_cents: int  # of the location (P7)


class HoldOverlapError(Exception):
    """Another hold overlaps the window, or the reservation_id already holds a different window."""


class UnknownDropoffError(NotAllowedError):
    """P7: dropoff_location_id names no location."""


async def _commit_hold(session: AsyncSession) -> None:
    """Postgres: the constraint on vehicle_holds (or the unique key) refused the row; answered as an overlap found by the query."""
    try:
        await session.commit()
    except IntegrityError:
        raise HoldOverlapError("the vehicle is held during that window") from None


def ends_after(when: datetime):
    """SQL condition. A one-way hold (P7) has no end until the vehicle has moved."""
    return (VehicleHold.end_at > when) | VehicleHold.dropoff_location_id.is_not(None)


def overlaps(start_at: datetime, end_at: datetime | None):
    """SQL condition: a hold overlaps [start_at, end_at). Half-open, so back-to-back is not an overlap. `end_at` None (P7): without an end."""
    return ends_after(start_at) if end_at is None else (VehicleHold.start_at < end_at) & ends_after(start_at)


def is_branch(location: Location | None) -> bool:
    """A company location; a host's pick-up point (P9, code "H-<id>") is none: no one-way rental ends there (PR #15 round 2)."""
    return location is not None and not location.code.startswith("H-")


async def _one_way_to(session: AsyncSession, location_id: int, dropoff_location_id: int | None) -> int | None:
    """Where a one-way rental from `location_id` ends; None when it is none."""
    if dropoff_location_id in (None, location_id):
        return None
    if not is_branch(await session.get(Location, dropoff_location_id)):
        raise UnknownDropoffError(f"location {dropoff_location_id} does not exist")
    return dropoff_location_id


async def create_hold(
    session_factory: async_sessionmaker[AsyncSession],
    vehicle_id: int,
    start_at: datetime,
    end_at: datetime,
    reservation_id: str,
    confirmation_code: str = "",
    replaces: str = "",
    location_id: int | None = None,
    dropoff_location_id: int | None = None,
) -> None:
    """`replaces` (P6): the key of the hold the caller will release next; it is no overlap. Same vehicle, or same class and location.
    `location_id` (P7): where the caller thinks the vehicle is; it may have moved since the price was asked for.
    `dropoff_location_id` (P7): a one-way rental, unless the vehicle is there already."""
    if end_at <= start_at:
        raise ValueError("end_at must be after start_at")
    async with session_factory() as session:
        await begin_write(session, Vehicle.id == vehicle_id)
        # FOR UPDATE (Postgres only): a release at the same moment is over before this reads, or waits for it.
        same = await session.scalar(select(VehicleHold).where(VehicleHold.reservation_id == reservation_id).with_for_update())
        if same is not None:
            if ((same.vehicle_id, same.start_at, same.end_at) == (vehicle_id, start_at, end_at)
                    and same.dropoff_location_id == await _one_way_to(session, (await session.get(Vehicle, vehicle_id)).location_id, dropoff_location_id)):
                if confirmation_code:  # booking had to draw another one
                    same.confirmation_code = confirmation_code
                    await session.commit()
                return  # idempotent retry
            raise HoldOverlapError(f"reservation {reservation_id} already holds another window")
        vehicle = await session.get(Vehicle, vehicle_id)
        if vehicle is None:
            raise VehicleNotFoundError(vehicle_id)
        if vehicle.retired_at is not None:
            raise NotAllowedError(f"vehicle {vehicle_id} is retired")
        if location_id is not None and location_id != vehicle.location_id:
            raise NotAllowedError(f"vehicle {vehicle_id} is not at location {location_id} any more")
        if replaces:
            old = await session.scalar(select(Vehicle).join(VehicleHold, VehicleHold.vehicle_id == Vehicle.id).where(
                VehicleHold.reservation_id == replaces, VehicleHold.kind == "RESERVATION"))
            if old is None or (old.vehicle_class, old.location_id) != (vehicle.vehicle_class, vehicle.location_id):
                raise NotAllowedError(f"vehicle {vehicle_id} cannot take the place of hold {replaces}")
        one_way_to = await _one_way_to(session, vehicle.location_id, dropoff_location_id)
        taken = await session.scalar(
            select(exists().where(VehicleHold.vehicle_id == vehicle_id, overlaps(start_at, None if one_way_to else end_at), VehicleHold.reservation_id != replaces))
        )
        if taken:
            raise HoldOverlapError(f"vehicle {vehicle_id} is held during that window")
        session.add(VehicleHold(vehicle_id=vehicle_id, start_at=start_at, end_at=end_at, reservation_id=reservation_id,
                                kind="RESERVATION", created_at=datetime.now(timezone.utc), confirmation_code=confirmation_code or None,
                                dropoff_location_id=one_way_to))
        await _commit_hold(session)


async def move_vehicle(session_factory: async_sessionmaker[AsyncSession], reservation_id: str) -> None:
    """P7, the return of a one-way rental: the vehicle belongs to the drop-off location, and the hold ends like any other. The two
    in one transaction, so no booking sees only one of them. Nothing to do when there is no such hold or it was done before."""
    async with session_factory() as session:
        await begin_write(session, Vehicle.id == select(VehicleHold.vehicle_id).where(VehicleHold.reservation_id == reservation_id).scalar_subquery())
        hold = await session.scalar(select(VehicleHold).where(
            VehicleHold.reservation_id == reservation_id, VehicleHold.dropoff_location_id.is_not(None)).with_for_update())
        if hold is not None:
            (await session.get(Vehicle, hold.vehicle_id)).location_id = hold.dropoff_location_id
            hold.dropoff_location_id = None
            await session.commit()


async def class_offer(session: AsyncSession, location_id: int, vehicle_class: str, start_at: datetime, end_at: datetime,
                      dropoff_location_id: int | None = None) -> ClassOffer | None:
    """P6: the free vehicle with the lowest id, at the daily rate of the class; None when no vehicle is free for the whole window.
    Counting free vehicles per day is not enough (docs/proposals/P6 Plan.md 2.2). P7: for a one-way rental, free without an end."""
    one_way = await _one_way_to(session, location_id, dropoff_location_id) is not None
    vehicle_id = await session.scalar(select(func.min(Vehicle.id)).where(
        Vehicle.location_id == location_id, Vehicle.vehicle_class == vehicle_class, Vehicle.retired_at.is_(None),
        Vehicle.owner_id.is_(None),  # P9: booking by class never assigns a host's vehicle
        ~exists().where(VehicleHold.vehicle_id == Vehicle.id, overlaps(start_at, None if one_way else end_at))))
    return None if vehicle_id is None else await _offer(session, vehicle_id, location_id, vehicle_class)


async def _offer(session: AsyncSession, vehicle_id: int, location_id: int, vehicle_class: str) -> ClassOffer:
    return ClassOffer(vehicle_id, await class_daily_rate(session, location_id, vehicle_class), (await session.get(Location, location_id)).airport_fee_cents)


async def create_class_hold(session_factory: async_sessionmaker[AsyncSession], location_id: int, vehicle_class: str, start_at: datetime,
                            end_at: datetime, reservation_id: str, confirmation_code: str = "",
                            dropoff_location_id: int | None = None) -> ClassOffer | None:
    """P6: pick and hold in one write transaction, so twenty at once never get the same vehicle. Answers as class_offer."""
    async with session_factory() as session:
        # Every vehicle of the class there: the next caller, and a retry of this key, read what this one wrote.
        await begin_write(session, Vehicle.location_id == location_id, Vehicle.vehicle_class == vehicle_class, Vehicle.owner_id.is_(None))
        same = await session.scalar(select(VehicleHold).where(VehicleHold.reservation_id == reservation_id))
        if same is not None:
            if (same.start_at, same.end_at, same.dropoff_location_id) != (
                    start_at, end_at, await _one_way_to(session, location_id, dropoff_location_id)):
                raise HoldOverlapError(f"reservation {reservation_id} already holds another window")
            if same.daily_rate_cents is not None:  # idempotent retry: the first answer (PR13-4)
                return ClassOffer(same.vehicle_id, same.daily_rate_cents, same.airport_fee_cents)
            return await _offer(session, same.vehicle_id, location_id, vehicle_class)  # a hold from before PR13-4
        offer = await class_offer(session, location_id, vehicle_class, start_at, end_at, dropoff_location_id)
        if offer is not None:
            session.add(VehicleHold(vehicle_id=offer.vehicle_id, start_at=start_at, end_at=end_at, reservation_id=reservation_id,
                                    kind="RESERVATION", created_at=datetime.now(timezone.utc), confirmation_code=confirmation_code or None,
                                    dropoff_location_id=await _one_way_to(session, location_id, dropoff_location_id),
                                    daily_rate_cents=offer.daily_rate_cents, airport_fee_cents=offer.airport_fee_cents))
            await _commit_hold(session)
        return offer


async def release_hold(session_factory: async_sessionmaker[AsyncSession], reservation_id: str) -> None:
    """Delete the reservation's hold; no hold is also success."""
    async with session_factory() as session:
        await session.execute(delete(VehicleHold).where(VehicleHold.reservation_id == reservation_id, VehicleHold.kind == "RESERVATION"))
        await session.commit()


HOLDS_PER_PAGE = 500


async def reservation_holds(session_factory: async_sessionmaker[AsyncSession], created_before: datetime, after: int) -> tuple[list[str], int | None]:
    """P6, for booking's clean-up: the keys of one page in the order they were created, and `after` of the next page (None: last)."""
    async with session_factory() as session:
        rows = (await session.execute(select(VehicleHold.id, VehicleHold.reservation_id).where(
            VehicleHold.id > after, VehicleHold.kind == "RESERVATION",
            or_(VehicleHold.created_at.is_(None), VehicleHold.created_at < created_before),
        ).order_by(VehicleHold.id).limit(HOLDS_PER_PAGE))).all()
    return [key for _, key in rows], rows[-1].id if len(rows) == HOLDS_PER_PAGE else None


def maintenance_id(key: str) -> int:
    """The id of a maintenance for the API, from the random UUID in its key. Not the row's id: SQLite gives the highest one out
    again after a delete, and an old id would then end a new maintenance (review PR #13, finding 1)."""
    return int(key.removeprefix("maintenance:").replace("-", "")[:ID_DIGITS], 16)


ID_DIGITS = 15  # hexadecimal, 60 bits: within the ids parse_id accepts


async def add_maintenance(session_factory: async_sessionmaker[AsyncSession], vehicle_id: int, start_at: datetime, end_at: datetime) -> int:
    """P6, card D4: the same overlap check and the same lock as create_hold. Returns its maintenance_id."""
    async with session_factory() as session:
        await begin_write(session, Vehicle.id == vehicle_id)
        if await session.get(Vehicle, vehicle_id) is None:
            raise VehicleNotFoundError(vehicle_id)
        in_the_way = (await session.scalars(select(VehicleHold).where(
            VehicleHold.vehicle_id == vehicle_id, overlaps(start_at, end_at)).order_by(VehicleHold.start_at, VehicleHold.id))).all()
        if in_the_way:
            raise MaintenanceConflictError([h.confirmation_code or h.reservation_id for h in in_the_way if h.kind == "RESERVATION"])
        row = VehicleHold(vehicle_id=vehicle_id, start_at=start_at, end_at=end_at, reservation_id=f"maintenance:{uuid.uuid4()}",
                          kind="MAINTENANCE", created_at=datetime.now(timezone.utc))
        session.add(row)
        try:
            await _commit_hold(session)
        except HoldOverlapError:  # Postgres: a booking took the window meanwhile
            raise MaintenanceConflictError([]) from None
        return maintenance_id(row.reservation_id)


async def end_maintenance(session_factory: async_sessionmaker[AsyncSession], maintenance_id: int) -> bool:
    """False when there is none with this id; the hold of a reservation is never one."""
    digits = f"{maintenance_id:0{ID_DIGITS}x}"
    if len(digits) > ID_DIGITS:
        return False
    key = f"maintenance:{digits[:8]}-{digits[8:12]}-{digits[12:]}"
    async with session_factory() as session:
        done = await session.execute(delete(VehicleHold).where(VehicleHold.reservation_id.startswith(key), VehicleHold.kind == "MAINTENANCE"))
        await session.commit()
        return done.rowcount == 1


class DaysBookedError(Exception):
    """P9: a reservation holds the vehicle on these days (datetimes at 00:00Z, ascending)."""

    def __init__(self, days: list[datetime]):
        super().__init__("a reservation holds the vehicle on some of these days")
        self.days = days


DAY = timedelta(days=1)


def _block_key(vehicle_id: int, day: datetime) -> str:
    """One key per vehicle and day, so the same day is never blocked twice."""
    return f"block:{vehicle_id}:{day:%Y-%m-%d}"


async def _host_vehicle(session: AsyncSession, vehicle_id: int, owner_id: str) -> Vehicle:
    vehicle = await session.get(Vehicle, vehicle_id)
    if vehicle is None or vehicle.owner_id != owner_id:
        raise VehicleNotFoundError(vehicle_id)
    return vehicle


async def block_days(session_factory: async_sessionmaker[AsyncSession], vehicle_id: int, owner_id: str, days: list[datetime]) -> None:
    """P9: an OWNER_BLOCK hold for [day, day + 1) each, under the same lock as create_hold, so a booking of the same day and the
    block never both win. Refused as a whole when a reservation overlaps one of the days; a day blocked already stays as it is."""
    async with session_factory() as session:
        await begin_write(session, Vehicle.id == vehicle_id)
        await _host_vehicle(session, vehicle_id, owner_id)
        booked = [day for day in days if await session.scalar(select(exists().where(
            VehicleHold.vehicle_id == vehicle_id, VehicleHold.kind == "RESERVATION", overlaps(day, day + DAY))))]
        if booked:
            raise DaysBookedError(booked)
        have = set(await session.scalars(select(VehicleHold.reservation_id).where(
            VehicleHold.reservation_id.in_([_block_key(vehicle_id, day) for day in days]))))
        now = datetime.now(timezone.utc)
        for day in days:
            if _block_key(vehicle_id, day) not in have:
                session.add(VehicleHold(vehicle_id=vehicle_id, start_at=day, end_at=day + DAY, reservation_id=_block_key(vehicle_id, day),
                                        kind="OWNER_BLOCK", created_at=now))
        await session.commit()


async def unblock_days(session_factory: async_sessionmaker[AsyncSession], vehicle_id: int, owner_id: str, days: list[datetime]) -> None:
    """P9: the days can be booked again; a day that is not blocked changes nothing."""
    async with session_factory() as session:
        await begin_write(session, Vehicle.id == vehicle_id)
        await _host_vehicle(session, vehicle_id, owner_id)
        await session.execute(delete(VehicleHold).where(
            VehicleHold.kind == "OWNER_BLOCK", VehicleHold.reservation_id.in_([_block_key(vehicle_id, day) for day in days])))
        await session.commit()
