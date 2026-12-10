import enum
from typing import Self

import strawberry
from graphql import GraphQLError
from sqlalchemy import exists, select
from sqlalchemy.orm import joinedload
from strawberry.federation import Schema
from strawberry.schema.config import StrawberryConfig
from strawberry.types import Info

from fleet_service import models
from fleet_service.holds import overlaps
from sequoia_common.scalars import SCALAR_MAP, DateTime


@strawberry.enum
class VehicleClass(enum.Enum):
    ECONOMY = "ECONOMY"
    COMPACT = "COMPACT"
    MIDSIZE = "MIDSIZE"
    FULLSIZE = "FULLSIZE"
    SUV = "SUV"
    LUXURY = "LUXURY"
    MINIVAN = "MINIVAN"
    TRUCK = "TRUCK"


@strawberry.enum
class Transmission(enum.Enum):
    AUTOMATIC = "AUTOMATIC"
    MANUAL = "MANUAL"


def _to_int(value: str) -> int | None:
    """Ids are numeric strings; anything else is simply 'not found'."""
    return int(value) if value.isascii() and value.isdigit() else None


async def _fetch_vehicles(info: Info, *conditions) -> list["Vehicle"]:
    stmt = select(models.Vehicle).options(joinedload(models.Vehicle.location)).where(*conditions).order_by(models.Vehicle.id)
    async with info.context["session_factory"]() as session:
        return [Vehicle.from_model(v) for v in (await session.scalars(stmt)).all()]


@strawberry.federation.type(keys=["id"])
class Location:
    id: strawberry.ID
    code: str = strawberry.field(description="Short unique code, e.g. DFW.")
    name: str
    city: str
    state: str = strawberry.field(description="Two-letter US state.")

    @classmethod
    def from_model(cls, m: models.Location) -> Self:
        return cls(id=strawberry.ID(str(m.id)), code=m.code, name=m.name, city=m.city, state=m.state)

    @classmethod
    async def resolve_reference(cls, info: Info, id: strawberry.ID) -> Self | None:
        key = _to_int(id)
        async with info.context["session_factory"]() as session:
            row = await session.get(models.Location, key) if key is not None else None
        return cls.from_model(row) if row else None


@strawberry.federation.type(keys=["id"])
class Vehicle:
    id: strawberry.ID
    make: str
    model: str
    year: int
    vehicle_class: VehicleClass
    seats: int
    transmission: Transmission
    daily_rate_cents: int = strawberry.field(description="Price per rental day in US cents.")
    location: Location

    @classmethod
    def from_model(cls, m: models.Vehicle) -> Self:
        return cls(
            id=strawberry.ID(str(m.id)), make=m.make, model=m.model, year=m.year,
            vehicle_class=VehicleClass(m.vehicle_class), seats=m.seats,
            transmission=Transmission(m.transmission), daily_rate_cents=m.daily_rate_cents,
            location=Location.from_model(m.location),
        )

    @classmethod
    async def resolve_reference(cls, info: Info, id: strawberry.ID) -> Self | None:
        key = _to_int(id)
        found = await _fetch_vehicles(info, models.Vehicle.id == key) if key is not None else []
        return found[0] if found else None


@strawberry.type
class Query:
    @strawberry.field(description="All rental locations, ordered by code.")
    async def locations(self, info: Info) -> list[Location]:
        async with info.context["session_factory"]() as session:
            rows = await session.scalars(select(models.Location).order_by(models.Location.code))
            return [Location.from_model(r) for r in rows]

    @strawberry.field(
        description=(
            "Vehicles ordered by id. Every argument is optional; filters combine with AND.\n"
            "pickupAt and returnAt go together: with both, only vehicles with no hold overlapping\n"
            "[pickupAt, returnAt) are returned. One without the other, or returnAt <= pickupAt,\n"
            "is an error with extensions.code INVALID_DATES."
        )
    )
    async def vehicles(
        self,
        info: Info,
        location_id: strawberry.ID | None = None,
        vehicle_class: VehicleClass | None = None,
        pickup_at: DateTime | None = None,
        return_at: DateTime | None = None,
    ) -> list[Vehicle]:
        conditions = []
        if (pickup_at is None) != (return_at is None) or (pickup_at is not None and return_at <= pickup_at):
            raise GraphQLError("pickupAt and returnAt go together, and returnAt must be after pickupAt",
                               extensions={"code": "INVALID_DATES"})
        if pickup_at is not None:
            conditions.append(~exists().where(
                models.VehicleHold.vehicle_id == models.Vehicle.id, overlaps(pickup_at, return_at)
            ))
        if location_id is not None:
            key = _to_int(location_id)
            if key is None:
                return []
            conditions.append(models.Vehicle.location_id == key)
        if vehicle_class is not None:
            conditions.append(models.Vehicle.vehicle_class == vehicle_class.value)
        return await _fetch_vehicles(info, *conditions)

    @strawberry.field(description="One vehicle, or null when the id is unknown.")
    async def vehicle(self, info: Info, id: strawberry.ID) -> Vehicle | None:
        return await Vehicle.resolve_reference(info, id)


schema = Schema(query=Query, config=StrawberryConfig(scalar_map=SCALAR_MAP))
