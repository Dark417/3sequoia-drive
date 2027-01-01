"""What an Admin changes in the catalogue (P6): vehicles, locations and class rates. Rules and error codes: contracts/graphql/fleet.graphqls.

Every change is one write transaction of `db.begin_write`, so it never runs between the check and the insert of a hold (holds.py).
"""
import re
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import joinedload

from fleet_service.db import begin_write
from fleet_service.holds import ends_after
from fleet_service.models import ClassRate, Location, Vehicle, VehicleHold
from sequoia_common.gql import business_error
from sequoia_common.ids import parse_id
from sequoia_common.text import clean_text

_CODE, _STATE = re.compile("[A-Z0-9]{2,8}"), re.compile("[A-Z]{2}")
YEARS, SEATS, RATES, AIRPORT_FEES = range(1990, 2101), range(1, 16), range(100, 1_000_001), range(100_001)


@asynccontextmanager
async def _writing(session_factory: async_sessionmaker[AsyncSession], vehicle_id: str | None = None, rates_of: str | None = None):
    """A transaction that has the write lock from the start; committed unless the block raises. Postgres (P8): the lock is the row
    of the vehicle that changes, as for a hold, or the row of the location whose rates change (two writers of one rate)."""
    async with session_factory() as session:
        key = parse_id(vehicle_id) if vehicle_id is not None else None
        await begin_write(session, *([Vehicle.id == key] if key is not None else []))
        if rates_of is not None and session.get_bind().dialect.name == "postgresql":
            await session.execute(select(Location.id).where(Location.id == parse_id(rates_of)).with_for_update())
        yield session
        await session.commit()


def vehicle_columns(make: str, model: str, year: int, seats: int, daily_rate_cents: int) -> dict:
    try:
        values = {"make": clean_text(make, 50), "model": clean_text(model, 50)}
    except ValueError:
        raise business_error("INVALID_VEHICLE", "make and model are 1 to 50 characters") from None
    if year not in YEARS or seats not in SEATS or daily_rate_cents not in RATES:
        raise business_error("INVALID_VEHICLE", "the year, the number of seats or the daily rate is out of range")
    return {**values, "year": year, "seats": seats, "daily_rate_cents": daily_rate_cents}


async def _location(session: AsyncSession, location_id: str) -> Location | None:
    key = parse_id(location_id)
    return await session.get(Location, key) if key is not None else None


async def _vehicle(session: AsyncSession, vehicle_id: str) -> Vehicle:
    key = parse_id(vehicle_id)
    row = key is not None and await session.get(Vehicle, key, options=[joinedload(Vehicle.location)])
    if not row:
        raise business_error("VEHICLE_NOT_FOUND", f"vehicle '{vehicle_id}' does not exist")
    return row


async def _known_location(session: AsyncSession, location_id: str) -> Location:
    location = await _location(session, location_id)
    if location is None or location.code.startswith(HOST_CODE):  # P9: a host's place is no branch (PR #15 round 2)
        raise business_error("INVALID_VEHICLE", f"location '{location_id}' does not exist")
    return location


async def add_vehicle(session_factory, columns: dict, vehicle_class: str, transmission: str, location_id: str) -> int:
    async with _writing(session_factory) as session:
        location = await _known_location(session, location_id)
        row = Vehicle(**columns, vehicle_class=vehicle_class, transmission=transmission, location=location)
        session.add(row)
        await session.flush()
        return row.id


async def update_vehicle(session_factory, vehicle_id: str, columns: dict, vehicle_class: str, transmission: str, location_id: str,
                         now: datetime) -> int:
    async with _writing(session_factory, vehicle_id) as session:
        row = await _vehicle(session, vehicle_id)
        if row.owner_id:  # P9: a host vehicle is the host's to change (PR #15 round 2)
            raise business_error("VEHICLE_NOT_FOUND", f"vehicle '{vehicle_id}' does not exist")
        location = await _known_location(session, location_id)
        if (row.vehicle_class, row.location_id) != (vehicle_class, location.id) and await session.scalar(select(exists().where(
                VehicleHold.vehicle_id == row.id, VehicleHold.kind == "RESERVATION", ends_after(now)))):
            raise business_error("VEHICLE_HAS_BOOKINGS", "the class and the location are fixed while a reservation holds the vehicle")
        for name, value in columns.items():
            setattr(row, name, value)
        row.vehicle_class, row.transmission, row.location = vehicle_class, transmission, location
        return row.id


async def set_retired(session_factory, vehicle_id: str, retired_at: datetime | None) -> int:
    """`retired_at` None: in use again. A vehicle that is retired already keeps its time."""
    async with _writing(session_factory, vehicle_id) as session:
        row = await _vehicle(session, vehicle_id)
        if retired_at is None or row.retired_at is None:
            row.retired_at = retired_at
        return row.id


def location_columns(code: str, name: str, city: str, state: str, opening_hours: str | None, airport_fee_cents: int | None) -> dict:
    if not _CODE.fullmatch(code) or not _STATE.fullmatch(state):
        raise business_error("INVALID_LOCATION", "the code is 2 to 8 of A-Z and 0-9, the state is two letters A-Z")
    if airport_fee_cents is not None and airport_fee_cents not in AIRPORT_FEES:
        raise business_error("INVALID_LOCATION", "the airport fee is out of range")
    try:
        return {"code": code, "name": clean_text(name, 100), "city": clean_text(city, 100), "state": state,
                "opening_hours": None if opening_hours is None else clean_text(opening_hours, 200),
                "airport_fee_cents": airport_fee_cents or 0}
    except ValueError:
        raise business_error("INVALID_LOCATION", "name and city are 1 to 100 characters, opening hours 1 to 200") from None


async def save_location(session_factory, location_id: str | None, columns: dict) -> Location:
    """`location_id` None: a new one. The unique constraint decides who gets a code."""
    async with _writing(session_factory) as session:
        row = Location() if location_id is None else await _location(session, location_id)
        if row is None:
            raise business_error("LOCATION_NOT_FOUND", f"location '{location_id}' does not exist")
        for name, value in columns.items():
            setattr(row, name, value)
        session.add(row)
        try:
            await session.flush()
        except IntegrityError:
            raise business_error("LOCATION_CODE_TAKEN", f"another location has the code {columns['code']}") from None
        return row


async def _rate_key(session: AsyncSession, location_id: str, vehicle_class: str) -> tuple[int, str]:
    location = await _location(session, location_id)
    if location is None:
        raise business_error("LOCATION_NOT_FOUND", f"location '{location_id}' does not exist")
    return location.id, vehicle_class


async def set_rate(session_factory, location_id: str, vehicle_class: str, daily_rate_cents: int) -> Location:
    if daily_rate_cents not in RATES:
        raise business_error("INVALID_RATE", "the daily rate is out of range")
    async with _writing(session_factory, rates_of=location_id) as session:
        key = await _rate_key(session, location_id, vehicle_class)
        await session.merge(ClassRate(location_id=key[0], vehicle_class=vehicle_class, daily_rate_cents=daily_rate_cents))
        return await session.get(Location, key[0])


async def clear_rate(session_factory, location_id: str, vehicle_class: str) -> bool:
    async with _writing(session_factory, rates_of=location_id) as session:
        row = await session.get(ClassRate, await _rate_key(session, location_id, vehicle_class))
        if row is not None:
            await session.delete(row)
        return row is not None


# --- P9: a host's own vehicles (contracts/graphql/fleet.graphqls, "Host vehicles") ---

HOST_CODE = "H-"  # Admin codes are A-Z0-9 only, so a host's place never collides with one


def host_place_columns(city: str, state: str, address: str) -> dict:
    """The pick-up place of HostVehicleInput; INVALID_VEHICLE when a field breaks its rule."""
    if not _STATE.fullmatch(state):
        raise business_error("INVALID_VEHICLE", "the state is two letters A-Z")
    try:
        return {"city": clean_text(city, 100), "state": state, "address": clean_text(address, 200)}
    except ValueError:
        raise business_error("INVALID_VEHICLE", "the city is 1 to 100 characters, the address 1 to 200") from None


async def _own_vehicle(session: AsyncSession, vehicle_id: str, owner_id: str) -> Vehicle:
    """One of this host's vehicles; any other id, a company vehicle included, is VEHICLE_NOT_FOUND."""
    key = parse_id(vehicle_id)
    row = key is not None and await session.get(Vehicle, key, options=[joinedload(Vehicle.location)])
    if not row or row.owner_id != owner_id:
        raise business_error("VEHICLE_NOT_FOUND", f"vehicle '{vehicle_id}' does not exist")
    return row


async def list_host_vehicle(session_factory, owner_id: str, columns: dict, vehicle_class: str, transmission: str, place: dict,
                            instant_book: bool) -> int:
    async with _writing(session_factory) as session:
        location = Location(code=f"{HOST_CODE}new-{owner_id}", name=place["city"], city=place["city"], state=place["state"],
                            airport_fee_cents=0)
        session.add(location)
        await session.flush()
        location.code = f"{HOST_CODE}{location.id}"
        row = Vehicle(**columns, vehicle_class=vehicle_class, transmission=transmission, location=location, owner_id=owner_id,
                      instant_book=instant_book, pickup_address=place["address"])
        session.add(row)
        await session.flush()
        return row.id


async def update_host_vehicle(session_factory, owner_id: str, vehicle_id: str, columns: dict, vehicle_class: str, transmission: str,
                              place: dict, instant_book: bool, now: datetime) -> int:
    """The location row stays the vehicle's own: a new place changes it in place."""
    async with _writing(session_factory, vehicle_id) as session:
        row = await _own_vehicle(session, vehicle_id, owner_id)
        place_now = {"city": row.location.city, "state": row.location.state, "address": row.pickup_address}
        if (row.vehicle_class, place_now) != (vehicle_class, place) and await session.scalar(select(exists().where(
                VehicleHold.vehicle_id == row.id, VehicleHold.kind == "RESERVATION", ends_after(now)))):
            raise business_error("VEHICLE_HAS_BOOKINGS", "the class and the pick-up place are fixed while a reservation holds the vehicle")
        for name, value in columns.items():
            setattr(row, name, value)
        row.vehicle_class, row.transmission, row.instant_book, row.pickup_address = vehicle_class, transmission, instant_book, place["address"]
        row.location.name, row.location.city, row.location.state = place["city"], place["city"], place["state"]
        return row.id


async def retire_host_vehicle(session_factory, owner_id: str, vehicle_id: str, now: datetime) -> int:
    async with _writing(session_factory, vehicle_id) as session:
        row = await _own_vehicle(session, vehicle_id, owner_id)
        if row.retired_at is None:
            row.retired_at = now
        return row.id


async def own_vehicle_id(session_factory, owner_id: str, vehicle_id: str) -> int:
    """VEHICLE_NOT_FOUND unless the vehicle is this host's."""
    async with session_factory() as session:
        return (await _own_vehicle(session, vehicle_id, owner_id)).id
