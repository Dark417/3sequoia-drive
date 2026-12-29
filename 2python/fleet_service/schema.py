import enum
import re
from datetime import date, datetime, time, timezone
from typing import Self

import strawberry
from graphql import GraphQLError
from sqlalchemy import exists, select
from sqlalchemy.orm import joinedload
from strawberry.schema.config import StrawberryConfig
from strawberry.types import Info

from fleet_service import catalogue, holds, models
from fleet_service.holds import overlaps
from fleet_service.rates import daily_rate
from sequoia_common.gql import Schema, business_error
from sequoia_common.ids import parse_id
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


CLASS_ORDER = {c: i for i, c in enumerate(VehicleClass)}  # "the order of the enum" in the contract


@strawberry.enum
class Transmission(enum.Enum):
    AUTOMATIC = "AUTOMATIC"
    MANUAL = "MANUAL"


@strawberry.enum
class VehicleSort(enum.Enum):
    PRICE_ASC = "PRICE_ASC"
    PRICE_DESC = "PRICE_DESC"


def admin_only(info: Info) -> None:
    """UNAUTHENTICATED, then FORBIDDEN unless the token says ADMIN. Call it before anything else."""
    who = info.context.get("identity")
    if who is None:
        raise business_error("UNAUTHENTICATED", "sign in first")
    if not who.is_admin:
        raise business_error("FORBIDDEN", "only an admin can do this")


_ORDER = {
    None: [],
    VehicleSort.PRICE_ASC: [daily_rate().asc()],
    VehicleSort.PRICE_DESC: [daily_rate().desc()],
}


async def _fetch_vehicles(info: Info, *conditions, sort: VehicleSort | None = None) -> list["Vehicle"]:
    """Ordered by id; with a sort, by price and then by id."""
    stmt = (select(models.Vehicle, daily_rate()).options(joinedload(models.Vehicle.location)).where(*conditions)
            .order_by(*_ORDER[sort], models.Vehicle.id))
    async with info.context["session_factory"]() as session:
        return [Vehicle.from_model(v, rate) for v, rate in (await session.execute(stmt)).all()]


async def _vehicle(info: Info, vehicle_id: int) -> "Vehicle":
    """What a mutation answers: the vehicle as it is stored now."""
    return (await _fetch_vehicles(info, models.Vehicle.id == vehicle_id))[0]


@strawberry.federation.type(keys=["id"])
class Location:
    id: strawberry.ID
    code: str = strawberry.field(description="Short unique code, e.g. DFW.")
    name: str
    city: str
    state: str = strawberry.field(description="Two-letter US state.")
    opening_hours: str | None = strawberry.field(default=None, description="P6: shown to customers, not enforced. Null when it is not known.")

    airport_fee_cents: int = strawberry.field(default=0, description="P7: added once to every rental that is picked up here. 0: none.")

    @classmethod
    def from_model(cls, m: models.Location) -> Self:
        return cls(id=strawberry.ID(str(m.id)), code=m.code, name=m.name, city=m.city, state=m.state, opening_hours=m.opening_hours,
                   airport_fee_cents=m.airport_fee_cents)

    @classmethod
    async def resolve_reference(cls, info: Info, id: strawberry.ID) -> Self | None:
        key = parse_id(id)
        async with info.context["session_factory"]() as session:
            row = await session.get(models.Location, key) if key is not None else None
        return cls.from_model(row) if row else None


@strawberry.enum(description="P9")
class OwnerType(enum.Enum):
    COMPANY = "COMPANY"
    HOST = "HOST"


@strawberry.federation.type(keys=["id"], description="P9: owned by the user subgraph; fleet knows only its id (resolving a reference gives the id back).")
class User:
    id: strawberry.ID

    @classmethod
    def resolve_reference(cls, id: strawberry.ID) -> Self:
        return cls(id=id)


@strawberry.federation.type(keys=["id"])
class Vehicle:
    id: strawberry.ID
    make: str
    model: str
    year: int
    vehicle_class: VehicleClass
    seats: int
    transmission: Transmission
    daily_rate_cents: int = strawberry.field(description=(
        "Price per rental day in US cents. P6: the class rate of its location and class when one is set, else ownDailyRateCents."))
    location: Location
    own_daily_rate_cents: int = strawberry.field(description="P6: the vehicle's own rate, used while its class has no rate at this location.")
    retired_at: DateTime | None = strawberry.field(default=None, description="P6: null while the vehicle is in use.")
    owner_type: OwnerType = strawberry.field(default=OwnerType.COMPANY, description="P9")
    owner: User | None = strawberry.field(default=None, description="P9: the host; null for a company vehicle. Only displayName is public (user.graphqls).")
    instant_book: bool = strawberry.field(default=True, description=(
        "P9: false: a request waits for the host to accept it (booking.graphqls). Always true for a company vehicle."))
    owner_id: strawberry.Private[str | None] = None

    @strawberry.field(description="P9: the blocked days from today (UTC) on, ascending, YYYY-MM-DD. Null unless the signed-in user owns the vehicle.")
    async def blocked_dates(self, info: Info) -> list[str] | None:
        who = info.context.get("identity")
        if who is None or self.owner_id is None or who.sub != self.owner_id:
            return None
        today = info.context["clock"]().astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        stmt = (select(models.VehicleHold.start_at).where(models.VehicleHold.vehicle_id == int(self.id), models.VehicleHold.kind == "OWNER_BLOCK",
                                                          models.VehicleHold.start_at >= today).order_by(models.VehicleHold.start_at))
        async with info.context["session_factory"]() as session:
            return [start.strftime("%Y-%m-%d") for start in await session.scalars(stmt)]

    @classmethod
    def from_model(cls, m: models.Vehicle, daily_rate_cents: int) -> Self:
        hosted = m.owner_id is not None
        return cls(
            id=strawberry.ID(str(m.id)), make=m.make, model=m.model, year=m.year,
            vehicle_class=VehicleClass(m.vehicle_class), seats=m.seats,
            transmission=Transmission(m.transmission), daily_rate_cents=daily_rate_cents,
            location=Location.from_model(m.location), own_daily_rate_cents=m.daily_rate_cents, retired_at=m.retired_at,
            owner_type=OwnerType.HOST if hosted else OwnerType.COMPANY, owner=User(id=strawberry.ID(m.owner_id)) if hosted else None,
            instant_book=m.instant_book or not hosted, owner_id=m.owner_id,
        )

    @classmethod
    async def resolve_reference(cls, info: Info, id: strawberry.ID) -> Self | None:
        key = parse_id(id)
        found = await _fetch_vehicles(info, models.Vehicle.id == key) if key is not None else []
        return found[0] if found else None


@strawberry.type(description="P6: what a customer sees when booking by class, e.g. Midsize, Toyota Camry or similar.")
class ClassOffer:
    vehicle_class: VehicleClass
    location: Location
    daily_rate_cents: int = strawberry.field(description=(
        "The class rate when one is set, else the lowest ownDailyRateCents of this class at this location\n"
        "(vehicles in use, free or not)."))
    example: Vehicle = strawberry.field(description="The free vehicle with the lowest id. An example, not a promise.")


@strawberry.type(description="P6")
class ClassRate:
    location: Location
    vehicle_class: VehicleClass
    daily_rate_cents: int


@strawberry.type(description="P6: a vehicle is out of service for [startAt, endAt).")
class Maintenance:
    id: strawberry.ID
    vehicle: Vehicle
    start_at: DateTime
    end_at: DateTime


async def _maintenance(info: Info, *conditions) -> list[Maintenance]:
    stmt = (select(models.VehicleHold).where(models.VehicleHold.kind == "MAINTENANCE", *conditions)
            .order_by(models.VehicleHold.start_at, models.VehicleHold.reservation_id))  # the order of the ids: holds.maintenance_id
    async with info.context["session_factory"]() as session:
        rows = (await session.scalars(stmt)).all()
    vehicles = {v.id: v for v in await _fetch_vehicles(info, models.Vehicle.id.in_({r.vehicle_id for r in rows}))}
    return [Maintenance(id=strawberry.ID(str(holds.maintenance_id(r.reservation_id))), vehicle=vehicles[str(r.vehicle_id)], start_at=r.start_at, end_at=r.end_at) for r in rows]


@strawberry.input(description=(
    "P6. Text fields here and in LocationInput follow the rule of ProfileInput (user.graphqls): spaces (U+0020) at both ends are\n"
    "dropped, then the length is counted in Unicode code points; control characters (U+0000 to U+001F, U+007F to U+009F) and\n"
    "unpaired surrogates are not allowed."
))
class VehicleInput:
    make: str = strawberry.field(description="1 to 50 characters.")
    model: str = strawberry.field(description="1 to 50 characters.")
    year: int = strawberry.field(description="1990 to 2100.")
    vehicle_class: VehicleClass
    seats: int = strawberry.field(description="1 to 15.")
    transmission: Transmission
    daily_rate_cents: int = strawberry.field(description="The vehicle's own rate: 100 to 1000000.")
    location_id: strawberry.ID

    def columns(self) -> dict:
        """The plain values; INVALID_VEHICLE when one breaks its rule."""
        return catalogue.vehicle_columns(self.make, self.model, self.year, self.seats, self.daily_rate_cents)


@strawberry.input(description="P6")
class LocationInput:
    code: str = strawberry.field(description="2 to 8 of A-Z and 0-9, exactly as given (no trimming, no change of case). Unique.")
    name: str = strawberry.field(description="1 to 100 characters.")
    city: str = strawberry.field(description="1 to 100 characters.")
    state: str = strawberry.field(description="Two letters A-Z, exactly as given.")
    opening_hours: str | None = strawberry.field(default=None, description="1 to 200 characters when given, e.g. Mon-Fri 08:00-18:00.")
    airport_fee_cents: int | None = strawberry.field(default=None, description="P7: 0 to 100000. Left out or null: 0. Reservations keep their price.")

    def columns(self) -> dict:
        """The plain values; INVALID_LOCATION when one breaks its rule."""
        return catalogue.location_columns(self.code, self.name, self.city, self.state, self.opening_hours, self.airport_fee_cents)


@strawberry.type
class Query:
    @strawberry.field(description="All rental locations, ordered by code.")
    async def locations(self, info: Info) -> list[Location]:
        async with info.context["session_factory"]() as session:
            rows = await session.scalars(select(models.Location).where(~models.Location.code.startswith(catalogue.HOST_CODE))  # P9, card D1
                                         .order_by(models.Location.code))
            return [Location.from_model(r) for r in rows]

    @strawberry.field(
        description=(
            "Vehicles ordered by id. Every argument is optional; filters combine with AND.\n"
            "pickupAt and returnAt go together: with both, only vehicles with no hold overlapping\n"
            "[pickupAt, returnAt) are returned. One without the other, or returnAt <= pickupAt,\n"
            "is an error with extensions.code INVALID_DATES.\n"
            "P6: minSeats keeps vehicles with at least that many seats. sort orders by dailyRateCents, then by id (both ways);\n"
            "without it the order is by id. Retired vehicles are never in this list.\n"
            "P9: ownerType keeps only company or only host vehicles; left out or null: both."
        )
    )
    async def vehicles(
        self,
        info: Info,
        location_id: strawberry.ID | None = None,
        vehicle_class: VehicleClass | None = None,
        pickup_at: DateTime | None = None,
        return_at: DateTime | None = None,
        min_seats: int | None = None,
        transmission: Transmission | None = None,
        sort: VehicleSort | None = None,
        owner_type: OwnerType | None = None,
    ) -> list[Vehicle]:
        conditions = [models.Vehicle.retired_at.is_(None)]
        if owner_type is not None:
            conditions.append(models.Vehicle.owner_id.is_(None) if owner_type is OwnerType.COMPANY else models.Vehicle.owner_id.is_not(None))
        if (pickup_at is None) != (return_at is None) or (pickup_at is not None and return_at <= pickup_at):
            raise GraphQLError("pickupAt and returnAt go together, and returnAt must be after pickupAt",
                               extensions={"code": "INVALID_DATES"})
        if pickup_at is not None:
            conditions.append(~exists().where(
                models.VehicleHold.vehicle_id == models.Vehicle.id, overlaps(pickup_at, return_at)
            ))
        if location_id is not None:
            key = parse_id(location_id)
            if key is None:
                return []
            conditions.append(models.Vehicle.location_id == key)
        if vehicle_class is not None:
            conditions.append(models.Vehicle.vehicle_class == vehicle_class.value)
        if min_seats is not None:
            conditions.append(models.Vehicle.seats >= min_seats)
        if transmission is not None:
            conditions.append(models.Vehicle.transmission == transmission.value)
        return await _fetch_vehicles(info, *conditions, sort=sort)

    @strawberry.field(description="One vehicle, or null when the id is unknown. A retired vehicle is still found here: old reservations show it.")
    async def vehicle(self, info: Info, id: strawberry.ID) -> Vehicle | None:
        return await Vehicle.resolve_reference(info, id)

    @strawberry.field(description=(
        "P6: the classes of this location with at least one vehicle free for the whole of [pickupAt, returnAt), in the order of\n"
        "the enum VehicleClass. returnAt <= pickupAt is INVALID_DATES. An unknown location gives an empty list."
    ))
    async def class_offers(self, info: Info, location_id: strawberry.ID, pickup_at: DateTime, return_at: DateTime) -> list[ClassOffer]:
        if return_at <= pickup_at:
            raise business_error("INVALID_DATES", "returnAt must be after pickupAt")
        key = parse_id(location_id)
        if key is None:
            return []
        async with info.context["session_factory"]() as session:
            found = {c: await holds.class_offer(session, key, c.value, pickup_at, return_at) for c in VehicleClass}
        offers = {c: offer for c, offer in found.items() if offer is not None}
        examples = {v.id: v for v in await _fetch_vehicles(info, models.Vehicle.id.in_([vehicle_id for vehicle_id, *_ in offers.values()]))}
        return [ClassOffer(vehicle_class=c, location=examples[str(vehicle_id)].location, daily_rate_cents=rate, example=examples[str(vehicle_id)])
                for c, (vehicle_id, rate, _) in offers.items()]

    @strawberry.field(description="Admin only (P6): every vehicle, retired ones too, ordered by id.")
    async def admin_vehicles(self, info: Info) -> list[Vehicle]:
        admin_only(info)
        return await _fetch_vehicles(info)

    @strawberry.field(description="Admin only (P6): the class rates that are set, ordered by location code, then in the order of the enum VehicleClass.")
    async def class_rates(self, info: Info) -> list[ClassRate]:
        admin_only(info)
        stmt = select(models.ClassRate, models.Location).join(models.Location, models.Location.id == models.ClassRate.location_id)
        async with info.context["session_factory"]() as session:
            rows = (await session.execute(stmt.order_by(models.Location.code))).all()
        rates = [ClassRate(location=Location.from_model(place), vehicle_class=VehicleClass(r.vehicle_class), daily_rate_cents=r.daily_rate_cents)
                 for r, place in rows]
        return sorted(rates, key=lambda r: (r.location.code, CLASS_ORDER[r.vehicle_class]))

    @strawberry.field(description="Admin only (P6): maintenance that is not over yet, ordered by startAt, then id.")
    async def maintenance(self, info: Info) -> list[Maintenance]:
        admin_only(info)
        return await _maintenance(info, models.VehicleHold.end_at > info.context["clock"]())


def signed_in(info: Info) -> str:
    """P9, host operations: the signed-in user's id, whatever the role; else UNAUTHENTICATED. Call it before anything else."""
    who = info.context.get("identity")
    if who is None:
        raise business_error("UNAUTHENTICATED", "sign in first")
    return who.sub


@strawberry.type
class Mutation:
    @strawberry.mutation(description="Admin only (P6): the vehicle can be found and booked at once.")
    async def add_vehicle(self, info: Info, input: VehicleInput) -> Vehicle:
        admin_only(info)
        return await _vehicle(info, await catalogue.add_vehicle(
            info.context["session_factory"], input.columns(), input.vehicle_class.value, input.transmission.value, input.location_id))

    @strawberry.mutation(description="Admin only (P6): replaces every field. Reservations keep their price.")
    async def update_vehicle(self, info: Info, id: strawberry.ID, input: VehicleInput) -> Vehicle:
        admin_only(info)
        return await _vehicle(info, await catalogue.update_vehicle(
            info.context["session_factory"], id, input.columns(), input.vehicle_class.value, input.transmission.value, input.location_id,
            info.context["clock"]()))

    @strawberry.mutation(description=(
        "Admin only (P6): takes the vehicle out of the catalogue. It cannot be searched, booked or given new dates any more;\n"
        "its reservations stay as they are (pick-up, return and cancel still work). Retiring it again changes nothing."
    ))
    async def retire_vehicle(self, info: Info, id: strawberry.ID) -> Vehicle:
        admin_only(info)
        now = info.context["clock"]().replace(microsecond=0)
        return await _vehicle(info, await catalogue.set_retired(info.context["session_factory"], id, now))

    @strawberry.mutation(description="Admin only (P6): undoes retireVehicle. Restoring a vehicle that is in use changes nothing.")
    async def restore_vehicle(self, info: Info, id: strawberry.ID) -> Vehicle:
        admin_only(info)
        return await _vehicle(info, await catalogue.set_retired(info.context["session_factory"], id, None))

    @strawberry.mutation(description="Admin only (P6).")
    async def add_location(self, info: Info, input: LocationInput) -> Location:
        admin_only(info)
        return Location.from_model(await catalogue.save_location(info.context["session_factory"], None, input.columns()))

    @strawberry.mutation(description="Admin only (P6): replaces every field; openingHours left out or null is cleared, airportFeeCents (P7) is 0 then.")
    async def update_location(self, info: Info, id: strawberry.ID, input: LocationInput) -> Location:
        admin_only(info)
        return Location.from_model(await catalogue.save_location(info.context["session_factory"], id, input.columns()))

    @strawberry.mutation(description="Admin only (P6): sets or replaces the daily rate of a class at a location. Reservations keep their price.")
    async def set_class_rate(self, info: Info, location_id: strawberry.ID, vehicle_class: VehicleClass, daily_rate_cents: int) -> ClassRate:
        admin_only(info)
        location = await catalogue.set_rate(info.context["session_factory"], location_id, vehicle_class.value, daily_rate_cents)
        return ClassRate(location=Location.from_model(location), vehicle_class=vehicle_class, daily_rate_cents=daily_rate_cents)

    @strawberry.mutation(description="Admin only (P6): each vehicle has its own rate again. False when no rate was set.")
    async def clear_class_rate(self, info: Info, location_id: strawberry.ID, vehicle_class: VehicleClass) -> bool:
        admin_only(info)
        return await catalogue.clear_rate(info.context["session_factory"], location_id, vehicle_class.value)

    @strawberry.mutation(description=(
        "Admin only (P6): nobody can book the vehicle for [startAt, endAt). Fractions of a second are dropped, then\n"
        "endAt <= startAt is INVALID_DATES. Refused when a reservation is in the way (MAINTENANCE_CONFLICT)."
    ))
    async def add_maintenance(self, info: Info, vehicle_id: strawberry.ID, start_at: DateTime, end_at: DateTime) -> Maintenance:
        admin_only(info)
        start_at, end_at = start_at.replace(microsecond=0), end_at.replace(microsecond=0)
        if end_at <= start_at:
            raise business_error("INVALID_DATES", "endAt must be after startAt")
        key = parse_id(vehicle_id)
        try:
            if key is None:
                raise holds.VehicleNotFoundError
            added = await holds.add_maintenance(info.context["session_factory"], key, start_at, end_at)
        except holds.VehicleNotFoundError:
            raise business_error("VEHICLE_NOT_FOUND", f"vehicle '{vehicle_id}' does not exist") from None
        except holds.MaintenanceConflictError as e:
            raise business_error("MAINTENANCE_CONFLICT", "the vehicle is booked or in maintenance during that time",
                                 confirmationCodes=e.codes) from None
        return Maintenance(id=strawberry.ID(str(added)), vehicle=await _vehicle(info, key), start_at=start_at, end_at=end_at)

    @strawberry.mutation(description="Admin only (P6): removes the maintenance, so the vehicle is free again at once. False when the id is unknown.")
    async def end_maintenance(self, info: Info, id: strawberry.ID) -> bool:
        admin_only(info)
        key = parse_id(id)
        return key is not None and await holds.end_maintenance(info.context["session_factory"], key)


@strawberry.input(description=(
    "P9: what a host fills in. make, model, year, vehicleClass, seats, transmission and dailyRateCents have the rules of VehicleInput\n"
    "(the same code checks both), and so do the text fields. The pick-up place becomes the vehicle's location: its code is H- and its\n"
    "id, name and city are the city, state is the state, airportFeeCents 0. The address is never on the Location (card D1): only a\n"
    "confirmed reservation shows it (booking.graphqls)."
))
class HostVehicleInput:
    make: str
    model: str
    year: int
    vehicle_class: VehicleClass
    seats: int
    transmission: Transmission
    daily_rate_cents: int
    city: str = strawberry.field(description="1 to 100 characters.")
    state: str = strawberry.field(description="Two letters A-Z, exactly as given.")
    address: str = strawberry.field(description="1 to 200 characters, e.g. 1200 Main St, Apt 4.")
    instant_book: bool | None = strawberry.field(default=None, description="Left out or null: true.")

    def columns(self) -> tuple[dict, dict]:
        """The vehicle's plain values and its pick-up place; INVALID_VEHICLE when one breaks its rule (the code of VehicleInput)."""
        return (catalogue.vehicle_columns(self.make, self.model, self.year, self.seats, self.daily_rate_cents),
                catalogue.host_place_columns(self.city, self.state, self.address))

    def books_at_once(self) -> bool:
        return self.instant_book is not False


@strawberry.type(name="Query")
class HostQuery(Query):
    @strawberry.field(description="P9: the signed-in user's own vehicles, retired ones too, ordered by id.")
    async def my_vehicles(self, info: Info) -> list[Vehicle]:
        return await _fetch_vehicles(info, models.Vehicle.owner_id == signed_in(info))


@strawberry.type(name="Mutation")
class HostMutation(Mutation):
    @strawberry.mutation(description="P9: the signed-in user lists a vehicle of their own. It can be found and booked at once (card D6).")
    async def list_my_vehicle(self, info: Info, input: HostVehicleInput) -> Vehicle:
        owner_id = signed_in(info)
        columns, place = input.columns()
        phone = await info.context["users"].phone(owner_id)
        if phone is None:  # the token outlived its account
            raise business_error("UNAUTHENTICATED", "sign in first")
        if not phone:
            raise business_error("PROFILE_INCOMPLETE", "save your profile (a phone number) before you list a vehicle")
        return await _vehicle(info, await catalogue.list_host_vehicle(
            info.context["session_factory"], owner_id, columns, input.vehicle_class.value, input.transmission.value, place, input.books_at_once()))

    @strawberry.mutation(description="P9: replaces every field of one of the signed-in user's vehicles. Reservations keep their price.")
    async def update_my_vehicle(self, info: Info, id: strawberry.ID, input: HostVehicleInput) -> Vehicle:
        owner_id = signed_in(info)
        columns, place = input.columns()
        return await _vehicle(info, await catalogue.update_host_vehicle(
            info.context["session_factory"], owner_id, id, columns, input.vehicle_class.value, input.transmission.value, place,
            input.books_at_once(), info.context["clock"]()))

    @strawberry.mutation(description="P9: as retireVehicle, for one of the signed-in user's vehicles. Its reservations stay as they are.")
    async def retire_my_vehicle(self, info: Info, id: strawberry.ID) -> Vehicle:
        owner_id = signed_in(info)
        now = info.context["clock"]().replace(microsecond=0)
        return await _vehicle(info, await catalogue.retire_host_vehicle(info.context["session_factory"], owner_id, id, now))

    @strawberry.mutation(description=(
        "P9: nobody can book the vehicle on these days (UTC). A day that is blocked already stays blocked; refused as a whole\n"
        "(DATES_BOOKED) when a reservation is in the way. Whichever comes first wins when a booking asks for the same day."
    ))
    async def block_dates(self, info: Info, vehicle_id: strawberry.ID, dates: list[str]) -> Vehicle:
        return await _change_days(info, vehicle_id, dates, holds.block_days)

    @strawberry.mutation(description="P9: the days can be booked again at once. A day that is not blocked changes nothing.")
    async def unblock_dates(self, info: Info, vehicle_id: strawberry.ID, dates: list[str]) -> Vehicle:
        return await _change_days(info, vehicle_id, dates, holds.unblock_days)


_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
DAYS_PER_CALL = 366  # contract (card P9-D1 = A): more distinct days in one call is INVALID_DATES; how far ahead a day lies does not matter


def _days(dates: list[str], now: datetime) -> list[datetime]:
    """P9: the distinct days at 00:00Z, ascending; INVALID_DATES for no day, a day that is not YYYY-MM-DD, one before today, or
    more than DAYS_PER_CALL days."""
    today = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    days = set()
    for text in dates:
        try:
            if not _DAY.fullmatch(text):
                raise ValueError
            day = datetime.combine(date.fromisoformat(text), time(), timezone.utc)
        except ValueError:
            raise business_error("INVALID_DATES", f"'{text}' is not a day YYYY-MM-DD") from None
        if day < today:
            raise business_error("INVALID_DATES", f"{text} is before today (UTC)")
        days.add(day)
    if len(days) > DAYS_PER_CALL:
        raise business_error("INVALID_DATES", f"more than {DAYS_PER_CALL} days in one call")
    if not days:
        raise business_error("INVALID_DATES", "give at least one day")
    return sorted(days)


async def _change_days(info: Info, vehicle_id: strawberry.ID, dates: list[str], change) -> Vehicle:
    """blockDates and unblockDates: the checks in the order of the contract, then `change` in one write transaction."""
    owner_id = signed_in(info)
    days = _days(dates, info.context["clock"]())
    key = parse_id(vehicle_id)
    try:
        if key is None:
            raise holds.VehicleNotFoundError
        await change(info.context["session_factory"], key, owner_id, days)
    except holds.VehicleNotFoundError:
        raise business_error("VEHICLE_NOT_FOUND", f"vehicle '{vehicle_id}' does not exist") from None
    except holds.DaysBookedError as e:
        raise business_error("DATES_BOOKED", "a reservation holds the vehicle on some of these days",
                             dates=[d.strftime("%Y-%m-%d") for d in e.days]) from None
    return await _vehicle(info, key)


schema = Schema(query=HostQuery, mutation=HostMutation, config=StrawberryConfig(scalar_map=SCALAR_MAP))
