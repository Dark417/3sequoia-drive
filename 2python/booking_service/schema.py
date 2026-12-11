import contextlib
import enum
import logging
import secrets
import uuid
from datetime import datetime
from typing import Self

import strawberry
from graphql import GraphQLError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from strawberry.federation import Schema
from strawberry.federation.schema_directives import Key
from strawberry.schema.config import StrawberryConfig
from strawberry.types import Info

from booking_service import models, pricing
from booking_service.fleet_client import FleetError, FleetUnreachableError, VehicleNotFoundError, VehicleUnavailableError
from sequoia_common.scalars import SCALAR_MAP, DateTime

log = logging.getLogger(__name__)

CUSTOMER_ID = "demo"  # P2 replaces this with the signed-in user
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no I, L, O, 0, 1
CODE_ATTEMPTS = 5


def business_error(code: str, message: str) -> GraphQLError:
    return GraphQLError(message, extensions={"code": code})


def new_confirmation_code() -> str:
    return "SQ-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))


@strawberry.enum
class ReservationStatus(enum.Enum):
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"


@strawberry.federation.type(keys=[Key(fields="id", resolvable=False)], description="Owned by the fleet subgraph; booking only references it by id.")
class Vehicle:
    id: strawberry.ID


@strawberry.type(description=(
    "days = ceil((returnAt - pickupAt) / 24h), at least 1.\n"
    "subtotalCents = days * dailyRateCents.\n"
    "taxCents = subtotalCents * 8.25%, rounded half up to a whole cent.\n"
    "totalCents = subtotalCents + taxCents."
))
class Quote:
    vehicle: Vehicle
    pickup_at: DateTime
    return_at: DateTime
    days: int
    daily_rate_cents: int
    subtotal_cents: int
    tax_cents: int
    total_cents: int


@strawberry.federation.type(keys=["id"])
class Reservation:
    id: strawberry.ID
    confirmation_code: str = strawberry.field(description="What the customer quotes at the counter, e.g. SQ-7K3M9P. Unique.")
    status: ReservationStatus
    vehicle: Vehicle
    pickup_at: DateTime
    return_at: DateTime
    days: int = strawberry.field(description="The price fixed at booking time; later rate changes do not alter it.")
    daily_rate_cents: int
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    created_at: DateTime

    @classmethod
    def from_model(cls, m: models.Reservation) -> Self:
        return cls(
            id=strawberry.ID(m.id), confirmation_code=m.confirmation_code, status=ReservationStatus(m.status),
            vehicle=Vehicle(id=strawberry.ID(m.vehicle_id)), pickup_at=m.pickup_at, return_at=m.return_at,
            days=m.days, daily_rate_cents=m.daily_rate_cents, subtotal_cents=m.subtotal_cents,
            tax_cents=m.tax_cents, total_cents=m.total_cents, created_at=m.created_at,
        )

    @classmethod
    async def resolve_reference(cls, info: Info, id: strawberry.ID) -> Self | None:
        async with info.context["session_factory"]() as session:
            row = await session.get(models.Reservation, str(id))
        return cls.from_model(row) if row and row.customer_id == CUSTOMER_ID else None


def _fleet_down(e: FleetError) -> GraphQLError:
    # Not a business error: no extensions.code, and never VEHICLE_UNAVAILABLE (Design Doc 4.6).
    if isinstance(e, FleetUnreachableError):
        return GraphQLError(f"fleet-service is not reachable: {e}")
    return GraphQLError(f"fleet-service gave an unexpected answer: {e}")


async def _price(info: Info, vehicle_id: str, pickup_at: datetime, return_at: datetime) -> pricing.Price:
    """Steps 1 to 3 of Design Doc 4.2, shared by quote and createReservation."""
    code = pricing.validate_times(pickup_at, return_at, info.context["clock"]())
    if code:
        raise business_error(code, "the rental times are not allowed")
    try:
        rate = await info.context["fleet"].get_daily_rate(vehicle_id)
    except VehicleNotFoundError:
        raise business_error("VEHICLE_NOT_FOUND", f"vehicle {vehicle_id!r} does not exist") from None
    except FleetError as e:
        raise _fleet_down(e) from e
    return pricing.quote(rate, pickup_at, return_at)


def _whole_seconds(t: datetime) -> datetime:
    """The API speaks in whole seconds; drop fractions so the hold, the row and the output agree."""
    return t.replace(microsecond=0)


async def _find(info: Info, confirmation_code: str) -> models.Reservation | None:
    async with info.context["session_factory"]() as session:
        return await session.scalar(select(models.Reservation).where(
            models.Reservation.confirmation_code == confirmation_code, models.Reservation.customer_id == CUSTOMER_ID,
        ))


@strawberry.type
class Query:
    @strawberry.field(description="Price for renting one vehicle for a time range. Reads only; holds nothing.")
    async def quote(self, info: Info, vehicle_id: strawberry.ID, pickup_at: DateTime, return_at: DateTime) -> Quote:
        pickup_at, return_at = _whole_seconds(pickup_at), _whole_seconds(return_at)
        p = await _price(info, vehicle_id, pickup_at, return_at)
        return Quote(
            vehicle=Vehicle(id=vehicle_id), pickup_at=pickup_at, return_at=return_at, days=p.days,
            daily_rate_cents=p.daily_rate_cents, subtotal_cents=p.subtotal_cents, tax_cents=p.tax_cents,
            total_cents=p.total_cents,
        )

    @strawberry.field(description="The current customer's reservations, newest first (by createdAt, then id).")
    async def reservations(self, info: Info) -> list[Reservation]:
        stmt = (select(models.Reservation).where(models.Reservation.customer_id == CUSTOMER_ID)
                .order_by(models.Reservation.created_at.desc(), models.Reservation.id))
        async with info.context["session_factory"]() as session:
            return [Reservation.from_model(r) for r in (await session.scalars(stmt)).all()]

    @strawberry.field(description="One of the current customer's reservations, or null when the code is unknown.")
    async def reservation(self, info: Info, confirmation_code: str) -> Reservation | None:
        row = await _find(info, confirmation_code)
        return Reservation.from_model(row) if row else None


@strawberry.type
class Mutation:
    @strawberry.mutation(description="Books the vehicle for [pickupAt, returnAt). The price is the quote for the same arguments.")
    async def create_reservation(self, info: Info, vehicle_id: strawberry.ID, pickup_at: DateTime, return_at: DateTime) -> Reservation:
        # Design Doc 4.2 and 4.4: hold first, then the row; a hold may outlive a reservation, never the reverse.
        pickup_at, return_at = _whole_seconds(pickup_at), _whole_seconds(return_at)
        price = await _price(info, vehicle_id, pickup_at, return_at)  # steps 1-3
        reservation_id = str(uuid.uuid4())  # step 4: the id exists before the hold, so the hold can be retried
        fleet = info.context["fleet"]
        try:
            await fleet.create_hold(vehicle_id, pickup_at, return_at, reservation_id)  # step 5
        except VehicleUnavailableError:
            raise business_error("VEHICLE_UNAVAILABLE", "the vehicle is booked for an overlapping time") from None
        except VehicleNotFoundError:
            raise business_error("VEHICLE_NOT_FOUND", f"vehicle {vehicle_id!r} does not exist") from None
        except FleetError as e:
            raise _fleet_down(e) from e
        try:
            row = await _insert(info, reservation_id, vehicle_id, pickup_at, return_at, price)  # step 6
        except Exception:
            with contextlib.suppress(FleetError):  # then the hold is an orphan (known issue), not a double booking
                await fleet.release_hold(reservation_id)
            raise
        return Reservation.from_model(row)

    @strawberry.mutation(description="CONFIRMED -> CANCELLED, and the vehicle is free again for that time range.")
    async def cancel_reservation(self, info: Info, confirmation_code: str) -> Reservation:
        row = await _find(info, confirmation_code)
        if row is None:
            raise business_error("RESERVATION_NOT_FOUND", f"no reservation {confirmation_code!r}")
        if row.status != ReservationStatus.CONFIRMED.value or info.context["clock"]() >= row.pickup_at:
            raise business_error("CANNOT_CANCEL", "only a confirmed reservation before pickup can be cancelled")
        # Design Doc 4.4: commit CANCELLED first, then release the hold.
        async with info.context["session_factory"]() as session:
            result = await session.execute(
                update(models.Reservation)
                .where(models.Reservation.id == row.id, models.Reservation.status == ReservationStatus.CONFIRMED.value)
                .values(status=ReservationStatus.CANCELLED.value)
            )
            await session.commit()
        if result.rowcount != 1:  # a concurrent cancel got there first
            raise business_error("CANNOT_CANCEL", "only a confirmed reservation before pickup can be cancelled")
        row.status = ReservationStatus.CANCELLED.value
        try:
            await info.context["fleet"].release_hold(row.id)
        except FleetError:
            # The cancel is committed and cannot be repeated; the hold stays as an orphan (known issue, Design Doc 4.4).
            log.warning("ReleaseHold failed for cancelled reservation %s", row.id, exc_info=True)
        return Reservation.from_model(row)


async def _insert(info: Info, reservation_id: str, vehicle_id: str, pickup_at: datetime, return_at: datetime,
                  price: pricing.Price) -> models.Reservation:
    """Insert the CONFIRMED row; a confirmation code that is already taken is drawn again."""
    for attempt in range(1, CODE_ATTEMPTS + 1):
        row = models.Reservation(
            id=reservation_id, confirmation_code=new_confirmation_code(), vehicle_id=vehicle_id,
            customer_id=CUSTOMER_ID, pickup_at=pickup_at, return_at=return_at,
            status=ReservationStatus.CONFIRMED.value, days=price.days, daily_rate_cents=price.daily_rate_cents,
            subtotal_cents=price.subtotal_cents, tax_cents=price.tax_cents, total_cents=price.total_cents,
            created_at=info.context["clock"](),
        )
        async with info.context["session_factory"]() as session:
            session.add(row)
            try:
                await session.commit()
                return row
            except IntegrityError:
                if attempt == CODE_ATTEMPTS:
                    raise
    raise AssertionError("unreachable")


schema = Schema(query=Query, mutation=Mutation, config=StrawberryConfig(scalar_map=SCALAR_MAP))
