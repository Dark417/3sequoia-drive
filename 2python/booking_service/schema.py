import asyncio
import contextlib
import enum
import logging
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Self

import strawberry
from graphql import GraphQLError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import make_transient
from strawberry.dataloader import DataLoader
from strawberry.federation.schema_directives import Key
from strawberry.schema.config import StrawberryConfig
from strawberry.types import Info

from booking_service import changes, counter, models, no_show, pending, pricing, reviews
from booking_service.db import commit_by
from booking_service.fleet_client import (TIMEOUT_SECONDS, ClassUnavailableError, FleetError, FleetUnreachableError, LocationNotFoundError, Offer,
                                          VehicleNotFoundError, VehicleUnavailableError)
from booking_service.payment_client import DeclinedError, PaymentError, PaymentUnreachableError
from booking_service.user_client import UserServiceError, UserServiceUnreachableError
from sequoia_common.gql import Schema, business_error
from sequoia_common.ids import is_unicode, parse_id
from sequoia_common.scalars import SCALAR_MAP, DateTime

log = logging.getLogger(__name__)

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no I, L, O, 0, 1
CODE_ATTEMPTS = 5
CREATE_CALLS_SECONDS = 4  # all gRPC calls of one createReservation; with SQLite's 5 s wait for the write lock below the gateway's 10 s
CREATE_SECONDS = 9  # after this no reservation is committed: the gateway has answered 504, or is about to
CHANGE_SECONDS = 8  # the same for changeReservationDates, which then still waits up to 1 s for the release of the old hold
UNDO_SECONDS = 1  # ReleaseHold after a CreateHold without an answer, and CreateHold again with another confirmation code
REQUEST_HOURS = timedelta(hours=24)  # P9, card D3: how long the host has to answer a request at most
ANSWER_BEFORE_PICKUP = timedelta(hours=1)  # ... and the answer comes at least this long before the pick-up
REQUEST_BEFORE_PICKUP = timedelta(hours=2)  # a request closer to the pick-up is TOO_LATE_TO_REQUEST


def signed_in(info: Info) -> str:
    """The signed-in customer's id (the token's sub), else UNAUTHENTICATED. Call it before anything else."""
    customer_id = info.context.get("customer_id")
    if not customer_id:
        raise business_error("UNAUTHENTICATED", "sign in first")
    return customer_id


def staff_only(info: Info) -> None:
    """UNAUTHENTICATED, then FORBIDDEN unless the token says STAFF or ADMIN. Call it before anything else."""
    signed_in(info)
    if not info.context.get("is_staff"):
        raise business_error("FORBIDDEN", "only staff can do this")


async def hands_over(info: Info, confirmation_code: str) -> None:
    """pickUp and returnVehicle (P9, card D5): on a host's vehicle the host only, whatever the role; else staff_only."""
    who = signed_in(info)
    host_id = None
    if is_unicode(confirmation_code):  # SQLite cannot take a lone surrogate: no such code
        async with info.context["session_factory"]() as session:
            host_id = await session.scalar(select(models.Reservation.host_id).where(models.Reservation.confirmation_code == confirmation_code))
    if host_id is None:
        staff_only(info)
    elif host_id != who:
        raise business_error("FORBIDDEN", "only the host hands over and takes back this vehicle")


def new_confirmation_code() -> str:
    return "SQ-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))


@strawberry.enum
class ReservationStatus(enum.Enum):
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    NO_SHOW = "NO_SHOW"
    PENDING = "PENDING"  # P9: waits for the host (acceptReservation)
    DECLINED = "DECLINED"  # P9: the host said no
    EXPIRED = "EXPIRED"  # P9: the host did not answer by expiresAt


@strawberry.enum(description="P6: the same enum as in fleet.graphqls; both must stay equal.")
class VehicleClass(enum.Enum):
    ECONOMY = "ECONOMY"
    COMPACT = "COMPACT"
    MIDSIZE = "MIDSIZE"
    FULLSIZE = "FULLSIZE"
    SUV = "SUV"
    LUXURY = "LUXURY"
    MINIVAN = "MINIVAN"
    TRUCK = "TRUCK"


@strawberry.enum(description="P10")
class ReviewRole(enum.Enum):
    CUSTOMER = "CUSTOMER"
    HOST = "HOST"


@strawberry.type(description="P10")
class Review:
    id: strawberry.ID
    author_role: ReviewRole = strawberry.field(description="Who wrote it: the customer or the host of the reservation.")
    author: "User" = strawberry.field(description="Only displayName is public.")
    stars: int
    text: str | None = strawberry.field(description="Null when the author wrote no text.")
    created_at: DateTime
    public: bool = strawberry.field(description=(
        "True when both sides have written theirs, or 14 days after returnedAt; false while it waits. A hidden review is never public."))

    @classmethod
    def from_model(cls, m: models.Review, public: bool) -> Self:
        return cls(id=strawberry.ID(str(m.id)), author_role=ReviewRole(m.author_role), author=User(id=strawberry.ID(m.author_id)), stars=m.stars,
                   text=m.text, created_at=m.created_at, public=public)


@strawberry.type(description="P10: one returned reservation of the host's, as the ledger fixed it at the return.")
class HostEarning:
    reservation: "Reservation"
    returned_at: DateTime
    base_cents: int = strawberry.field(description="subtotalCents + lateFeeCents of the reservation (card D3).")
    platform_fee_cents: int
    earning_cents: int = strawberry.field(description="baseCents - platformFeeCents.")


@strawberry.federation.type(keys=["id"], description=(
    "Owned by the fleet subgraph. P10: booking adds the ratings; the gateway asks for many vehicles in one request, and booking answers\n"
    "them with one query. All three fields are null when booking cannot answer: the search still works without ratings."))
class Vehicle:
    id: strawberry.ID

    @strawberry.field(description=(
        "P10: the average stars of the public customer reviews, rounded half up to one decimal; null when there are none (the UI shows New)."))
    async def rating(self, info: Info) -> float | None:
        return (await _ratings(info).load(self.id)).rating

    @strawberry.field(description="P10: the number of public customer reviews.")
    async def review_count(self, info: Info) -> int | None:
        return (await _ratings(info).load(self.id)).count

    @strawberry.field(description=(
        "P10: the public customer reviews, newest first (by createdAt, then id); first is 1 to 50 (default 10), after is the id of the last\n"
        "review of the page before (unknown: an empty list)."))
    async def reviews(self, info: Info, first: int | None = None, after: strawberry.ID | None = None) -> list[Review] | None:
        first = 10 if first is None else first
        if not 1 <= first <= 50:
            raise business_error("BAD_USER_INPUT", "first is 1 to 50")
        after_id = None if after is None else parse_id(after)
        if after is not None and after_id is None:
            return []
        async with info.context["session_factory"]() as session:
            rows = await reviews.of_vehicle(session, self.id, info.context["clock"](), first, after_id)
        return [Review.from_model(r, True) for r in rows]

    @classmethod
    def resolve_reference(cls, id: strawberry.ID) -> "Vehicle":
        return cls(id=id)


def _ratings(info: Info) -> DataLoader[str, reviews.Rating]:
    return _loader(info, "ratings_loader", reviews.ratings)


def _reservation_reviews(info: Info) -> DataLoader[str, list[models.Review]]:
    """One loader per request, shared by `myReview` and `reviews`: the reviews of a page of reservations are one query."""
    loader = info.context.get("reviews_loader")
    if loader is None:
        async def load(keys: list[str]) -> list[list[models.Review]]:
            async with info.context["session_factory"]() as session:
                return await reviews.of_reservations(session, keys)
        loader = info.context["reviews_loader"] = DataLoader(load_fn=load)
    return loader


def _loader(info: Info, name: str, query: Callable[..., Awaitable[list[reviews.Rating]]]) -> DataLoader[str, reviews.Rating]:
    """One loader per request: the gateway's many Vehicle representations, or a host's many reservations, become one GROUP BY (card D6)."""
    loader = info.context.get(name)
    if loader is None:
        async def load(keys: list[str]) -> list[reviews.Rating]:
            async with info.context["session_factory"]() as session:
                return await query(session, keys, info.context["clock"]())
        loader = info.context[name] = DataLoader(load_fn=load)
    return loader


@strawberry.federation.type(keys=[Key(fields="id", resolvable=False)], description="P7. Owned by the fleet subgraph; booking only references it by id.")
class Location:
    id: strawberry.ID


def _location(location_id: str | None) -> Location | None:
    return None if location_id is None else Location(id=strawberry.ID(location_id))


@strawberry.enum(description="P7")
class LineItemKind(enum.Enum):
    RENTAL = "RENTAL"
    WEEKLY_DISCOUNT = "WEEKLY_DISCOUNT"
    MONTHLY_DISCOUNT = "MONTHLY_DISCOUNT"
    OPTION = "OPTION"
    ONE_WAY_FEE = "ONE_WAY_FEE"
    AIRPORT_FEE = "AIRPORT_FEE"
    TAX = "TAX"


@strawberry.type(description=(
    "P7: one line of the price, always in this order: RENTAL, WEEKLY_DISCOUNT or MONTHLY_DISCOUNT, OPTION (in the order of rentalOptions),\n"
    "ONE_WAY_FEE, AIRPORT_FEE, TAX. RENTAL and TAX are always there, the others only when they are not 0. amountCents:\n"
    "RENTAL = subtotalCents.\n"
    "WEEKLY_DISCOUNT = -(RENTAL * 10%) from 7 days on, MONTHLY_DISCOUNT = -(RENTAL * 20%) from 28 days on; the percentage is rounded\n"
    "half up to a whole cent, then made negative. Never both.\n"
    "OPTION = days * dailyPriceCents * quantity.\n"
    "ONE_WAY_FEE = 7500, once. AIRPORT_FEE = the pick-up location's airportFeeCents, once.\n"
    "TAX = taxCents."
))
class LineItem:
    kind: LineItemKind
    option_code: str | None = strawberry.field(description="The code of the RentalOption; null when kind is not OPTION.")
    quantity: int = strawberry.field(description="1 when kind is not OPTION.")
    amount_cents: int = strawberry.field(description="Negative for a discount.")

    @classmethod
    def list_of(cls, items: Iterable[pricing.Item]) -> list[Self]:
        return [cls(kind=LineItemKind(i.kind), option_code=i.option_code, quantity=i.quantity, amount_cents=i.amount_cents) for i in items]


@strawberry.type(description="P7")
class RentalOption:
    code: str = strawberry.field(description="INSURANCE, CHILD_SEAT or EXTRA_DRIVER.")
    name: str
    daily_price_cents: int = strawberry.field(description="For one, per rental day.")
    max_quantity: int


@strawberry.input(description="P7")
class OptionInput:
    code: str
    quantity: int


@strawberry.enum(description="P7: simulated cards. There is no card number anywhere.")
class PaymentMethod(enum.Enum):
    TEST_APPROVED = "TEST_APPROVED"
    TEST_DECLINED = strawberry.enum_value("TEST_DECLINED", description="Always declined: PAYMENT_DECLINED.")
    TEST_TIMEOUT = strawberry.enum_value("TEST_TIMEOUT", description="The bank never answers in time: PAYMENT_TIMEOUT.")


@strawberry.enum(description="P7")
class PaymentKind(enum.Enum):
    AUTHORIZED = strawberry.enum_value("AUTHORIZED", description="The amount is reserved on the card.")
    CAPTURED = strawberry.enum_value("CAPTURED", description="The authorized amount is taken (at the return).")
    CHARGED = strawberry.enum_value("CHARGED", description="Taken on top of the authorized amount: the late fee.")
    VOIDED = strawberry.enum_value("VOIDED", description="The authorization is given back.")


PAYMENT_KINDS = {"AUTHORIZE": PaymentKind.AUTHORIZED, "CAPTURE": PaymentKind.CAPTURED, "CHARGE": PaymentKind.CHARGED, "VOID": PaymentKind.VOIDED}


@strawberry.type(description="P7: one row of the ledger.")
class Payment:
    kind: PaymentKind
    amount_cents: int
    at: DateTime


@strawberry.federation.type(keys=[Key(fields="id", resolvable=False)], description="Owned by the user subgraph; booking only references it by id.")
class User:
    id: strawberry.ID


@strawberry.type(description=(
    "days = ceil((returnAt - pickupAt) / 24h), at least 1.\n"
    "subtotalCents = days * dailyRateCents.\n"
    "taxCents = (subtotalCents + every other line item) * 8.25%, rounded half up to a whole cent.\n"
    "totalCents = the sum of lineItems.\n"
    "Without a discount, options, a one-way fee and an airport fee (all P7) that is subtotalCents + taxCents, as before P7."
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
    line_items: list[LineItem] = strawberry.field(description="P7")
    pickup_location: Location = strawberry.field(description="P7: where the vehicle is now.")
    dropoff_location: Location = strawberry.field(description="P7: the pick-up location unless it is a one-way rental.")


_ADDRESS_SHOWN = {ReservationStatus.CONFIRMED, ReservationStatus.ACTIVE, ReservationStatus.COMPLETED}  # P9, card D1


@strawberry.federation.type(keys=["id"])
class Reservation:
    id: strawberry.ID
    confirmation_code: str = strawberry.field(description="What the customer quotes at the counter, e.g. SQ-7K3M9P. Unique.")
    status: ReservationStatus
    customer: User = strawberry.field(description="Who booked it. The signed-in customer, except in staff operations.")
    vehicle: Vehicle
    pickup_at: DateTime
    return_at: DateTime
    days: int = strawberry.field(description="The price fixed at booking time; later rate changes do not alter it.")
    daily_rate_cents: int
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    created_at: DateTime
    picked_up_at: DateTime | None = strawberry.field(default=None, description="P5: null until pick-up.")
    odometer_out: int | None = None
    fuel_out: int | None = strawberry.field(default=None, description="Eighths of a tank, 0 to 8.")
    returned_at: DateTime | None = strawberry.field(default=None, description="P5: null until return.")
    odometer_in: int | None = None
    fuel_in: int | None = strawberry.field(default=None, description="Eighths of a tank, 0 to 8.")
    late_fee_cents: int | None = strawberry.field(default=None, description=(
        "Null until return. With late = returnedAt - returnAt: 0 when late <= 29 minutes; otherwise\n"
        "floor(late / 24h) * dailyRateCents + min(dailyRateCents, ceil(dailyRateCents * h / 6)),\n"
        "where h = the hours started in the rest of late (ceil; 0 when nothing is left)."
    ))
    final_total_cents: int | None = strawberry.field(default=None, description="Null until return. totalCents + lateFeeCents.")
    booked_class: VehicleClass | None = strawberry.field(default=None, description=(
        "P6: the class the customer booked, or null when they booked this very vehicle. Until pick-up, show \"class or similar\" and\n"
        "not the vehicle: Staff may still swap it."
    ))

    line_items: list[LineItem] = strawberry.field(default_factory=list, description=(
        "P7: the price as it was booked; the sum is totalCents. The late fee is not in it. Reservations from before P7: RENTAL and TAX."))
    pickup_location: Location | None = strawberry.field(default=None, description=(
        "P7: the vehicle's location when it was booked. Null for reservations from before P7."))
    dropoff_location: Location | None = strawberry.field(default=None, description=(
        "P7: the pick-up location unless it is a one-way rental. Null for reservations from before P7."))

    payment_pending: bool = strawberry.field(default=False, description=(
        "P7: the return, cancel or no-show still has to reach payment-service; booking-service tries again every minute."))
    # P9-F0-T1: the contract; host is filled from the row since P9-F1-T1, the others come with P9-F4 and F5.
    host: User | None = strawberry.field(default=None, description=(
        "P9: the host of the vehicle as it was booked; null for a company vehicle. Only displayName is public."))
    expires_at: DateTime | None = strawberry.field(default=None, description=(
        "P9: until when the host can accept a request; null when the reservation did not wait for the host."))
    cancelled_by_host: bool = strawberry.field(default=False, description="P9: true when the host cancelled it (hostCancelReservation).")
    address: strawberry.Private[str | None] = None
    @strawberry.field(description=(
        "P10: the customer's average stars from hosts' public reviews, one decimal; for the host of this reservation only (null for anyone\n"
        "else), and null when the customer has no public review yet."))
    async def customer_rating(self, info: Info) -> float | None:
        if self.host is None or info.context.get("customer_id") != self.host.id:
            return None
        return (await _loader(info, "customer_ratings_loader", reviews.customer_ratings).load(self.customer.id)).rating

    @strawberry.field(description="P10: the signed-in user's own review of this reservation, public or not; null when they have not written one.")
    async def my_review(self, info: Info) -> Review | None:
        viewer = info.context.get("customer_id")
        role = ReviewRole.CUSTOMER if viewer == self.customer.id else ReviewRole.HOST if self.host and viewer == self.host.id else None
        both = await self._reviews(info)
        return next((r for r in both if r.author_role == role), None)

    @strawberry.field(description="P10: the public reviews of this reservation (both sides), oldest first.")
    async def reviews(self, info: Info) -> list[Review]:
        return [r for r in await self._reviews(info) if r.public]

    async def _reviews(self, info: Info) -> list[Review]:
        rows = await _reservation_reviews(info).load(self.id)
        now = info.context["clock"]()
        host_id = self.host.id if self.host else None
        return [Review.from_model(r, reviews.is_public(r, rows, host_id, self.returned_at, now)) for r in rows]

    @strawberry.field(description=(
        "P9: the host's pick-up address, for the customer and the host of this reservation, and only while it is CONFIRMED, ACTIVE or\n"
        "COMPLETED (card D1). Null otherwise and for a company vehicle."))
    def pickup_address(self, info: Info) -> str | None:
        viewer = info.context.get("customer_id")
        if self.address is None or self.status not in _ADDRESS_SHOWN or viewer not in (self.customer.id, self.host and self.host.id):
            return None
        return self.address

    @strawberry.field(description=(
        "P7: every step so far, oldest first; empty for a reservation from before P7 that is not returned. Null when payment-service\n"
        "does not answer."
    ))
    async def payments(self, info: Info) -> list[Payment] | None:
        try:
            return [Payment(kind=PAYMENT_KINDS[e.kind], amount_cents=e.amount_cents, at=e.at) for e in await info.context["payments"].entries(self.id)
                    if e.kind in PAYMENT_KINDS]  # P10: never the host's share (HOST_EARNING, PLATFORM_FEE)
        except PaymentError:
            log.warning("ListEntries failed for reservation %s", self.id, exc_info=True)
            return None

    @classmethod
    def from_model(cls, m: models.Reservation) -> Self:
        return cls(
            id=strawberry.ID(m.id), confirmation_code=m.confirmation_code, status=ReservationStatus(m.status),
            customer=User(id=strawberry.ID(m.customer_id)), vehicle=Vehicle(id=strawberry.ID(m.vehicle_id)), pickup_at=m.pickup_at, return_at=m.return_at,
            days=m.days, daily_rate_cents=m.daily_rate_cents, subtotal_cents=m.subtotal_cents,
            tax_cents=m.tax_cents, total_cents=m.total_cents, created_at=m.created_at,
            picked_up_at=m.picked_up_at, odometer_out=m.odometer_out, fuel_out=m.fuel_out,
            returned_at=m.returned_at, odometer_in=m.odometer_in, fuel_in=m.fuel_in,
            late_fee_cents=m.late_fee_cents, final_total_cents=m.final_total_cents,
            booked_class=VehicleClass(m.booked_class) if m.booked_class else None,
            payment_pending=m.payment_pending, expires_at=m.expires_at, cancelled_by_host=m.cancelled_by_host, host=User(id=strawberry.ID(m.host_id)) if m.host_id else None, address=m.pickup_address, line_items=LineItem.list_of(m.items), pickup_location=_location(m.pickup_location_id), dropoff_location=_location(m.dropoff_location_id),
        )

    @classmethod
    async def resolve_reference(cls, info: Info, id: strawberry.ID) -> Self | None:
        customer_id = info.context.get("customer_id")
        if not customer_id:
            return None
        async with info.context["session_factory"]() as session:
            row = await session.scalar(select(models.Reservation).where(
                models.Reservation.id == str(id), models.Reservation.customer_id == customer_id,
            ))
        return cls.from_model(row) if row else None


def _fleet_down(e: FleetError) -> GraphQLError:
    # Not a business error: no extensions.code, and never VEHICLE_UNAVAILABLE (Design Doc 4.6).
    if isinstance(e, FleetUnreachableError):
        return GraphQLError(f"fleet-service is not reachable: {e}")
    return GraphQLError(f"fleet-service gave an unexpected answer: {e}")


def _users_down(e: UserServiceError) -> GraphQLError:
    """As _fleet_down: no extensions.code. An unknown licence never lets a booking through."""
    if isinstance(e, UserServiceUnreachableError):
        return GraphQLError(f"user-service is not reachable: {e}")
    return GraphQLError(f"user-service gave an unexpected answer: {e}")


def _not_paid(e: DeclinedError | PaymentError) -> GraphQLError:
    if isinstance(e, DeclinedError):
        return business_error("PAYMENT_DECLINED", "the card was declined")
    if isinstance(e, PaymentUnreachableError):  # down, or too slow: booking cannot tell, and does the same
        return business_error("PAYMENT_TIMEOUT", "the bank did not answer in time; nothing was charged")
    return GraphQLError(f"payment-service gave an unexpected answer: {e}")


def _check_times(info: Info, pickup_at: datetime, return_at: datetime) -> None:
    code = pricing.validate_times(pickup_at, return_at, info.context["clock"]())
    if code:
        raise business_error(code, "the rental times are not allowed")


async def _check_licence(info: Info, customer_id: str, pickup_at: datetime, timeout: float) -> None:
    """Only a date on file that is before the pick-up date (UTC) blocks; no date does not (user's card, 2026-12-15)."""
    try:
        customer = await info.context["users"].get_customer(customer_id, timeout)
    except UserServiceError as e:
        raise _users_down(e) from e
    if customer is None:  # the token outlived its account
        raise business_error("UNAUTHENTICATED", "sign in first")
    if customer.license_expires_on is not None and customer.license_expires_on < pickup_at.astimezone(timezone.utc).date():
        raise business_error("LICENSE_EXPIRED", "the driving licence on file expires before the pick-up date")


async def _vehicle_offer(info: Info, vehicle_id: str, timeout: float = TIMEOUT_SECONDS) -> Offer:
    """Step 2 of Design Doc 4.2, shared by quote and createReservation."""
    try:
        return await info.context["fleet"].get_vehicle(vehicle_id, timeout)
    except VehicleNotFoundError:
        raise business_error("VEHICLE_NOT_FOUND", f"vehicle '{vehicle_id}' does not exist") from None
    except FleetError as e:
        raise _fleet_down(e) from e


def _check_host_rules(info: Info, offer: Offer, wanted: "Wanted", viewer: str | None, booking: bool) -> None:
    """P9, after VEHICLE_NOT_FOUND: OWN_VEHICLE, NOT_FOR_HOST_VEHICLES (card D8), then (booking only) TOO_LATE_TO_REQUEST."""
    if not offer.owner_id:
        return
    if viewer and offer.owner_id == viewer:
        raise business_error("OWN_VEHICLE", "this is your own vehicle")
    if wanted.options or wanted.one_way_to(offer.location_id):
        raise business_error("NOT_FOR_HOST_VEHICLES", "a host's vehicle has no options and no one-way rental")
    if booking and not offer.instant_book and wanted.pickup_at - info.context["clock"]() < REQUEST_BEFORE_PICKUP:
        raise business_error("TOO_LATE_TO_REQUEST", "the host could not answer in time: the pick-up is less than 2 hours away")


@dataclass(frozen=True)
class Wanted:
    """What the customer asks for; the same for a quote and a booking, for one vehicle and for a class. The times are checked."""

    pickup_at: datetime
    return_at: datetime
    options: dict[str, int]
    dropoff_location_id: str | None  # as given: None is the pick-up location, and so is its id

    @classmethod
    def checked(cls, info: Info, pickup_at: datetime, return_at: datetime, options: list[OptionInput] | None,
                dropoff_location_id: str | None) -> Self:
        """The rules that need no other service, in the contract's order."""
        pickup_at, return_at = _whole_seconds(pickup_at), _whole_seconds(return_at)
        _check_times(info, pickup_at, return_at)
        try:
            chosen = pricing.chosen_options((o.code, o.quantity) for o in options or [])
        except ValueError:
            raise business_error("INVALID_OPTION", "an option is unknown, given twice or over its limit") from None
        return cls(pickup_at, return_at, chosen, dropoff_location_id)

    def one_way_to(self, pickup_location_id: str) -> str:
        """The drop-off location of a one-way rental from there, else ""."""
        return "" if self.dropoff_location_id in (None, pickup_location_id) else self.dropoff_location_id

    async def check_dropoff(self, info: Info, pickup_location_id: str, timeout: float = TIMEOUT_SECONDS) -> None:
        """Only a one-way drop-off is asked of fleet: the pick-up location itself may be a host's place, which GetLocation hides."""
        if self.dropoff_location_id in (None, pickup_location_id):
            return
        try:
            await info.context["fleet"].check_location(self.dropoff_location_id, timeout)
        except LocationNotFoundError:
            raise business_error("LOCATION_NOT_FOUND", f"location '{self.dropoff_location_id}' does not exist") from None

    def price(self, offer: Offer) -> pricing.Price:
        return pricing.quote(offer.daily_rate_cents, self.pickup_at, self.return_at, options=self.options, airport_fee_cents=offer.airport_fee_cents,
                             one_way_fee_cents=pricing.ONE_WAY_FEE if self.one_way_to(offer.location_id) else 0)

    def quote(self, offer: Offer) -> Quote:
        return _quote(offer.vehicle_id, self.pickup_at, self.return_at, self.price(offer), offer.location_id, self.one_way_to(offer.location_id) or offer.location_id)


def _whole_seconds(t: datetime) -> datetime:
    """The API speaks in whole seconds; drop fractions so the hold, the row and the output agree."""
    return t.replace(microsecond=0)


async def _list(info: Info, condition) -> list[Reservation]:
    """Newest first: by createdAt, then id."""
    stmt = select(models.Reservation).where(condition).order_by(models.Reservation.created_at.desc(), models.Reservation.id)
    async with info.context["session_factory"]() as session:
        return [Reservation.from_model(r) for r in (await session.scalars(stmt)).all()]


async def _at_the_counter(confirmation_code: str, change: Awaitable[models.Reservation]) -> Reservation:
    try:
        return Reservation.from_model(await change)
    except counter.InvalidReadingError:
        raise business_error("INVALID_READING", "the odometer or fuel reading is not possible") from None
    except counter.NotFoundError:
        raise business_error("RESERVATION_NOT_FOUND", f"no reservation '{confirmation_code}'") from None
    except counter.InvalidTransitionError:
        raise business_error("INVALID_TRANSITION", "the reservation's status does not allow this") from None
    except counter.NotReturnedError:
        raise business_error("VEHICLE_NOT_RETURNED", "another reservation still has this vehicle") from None
    except counter.InvalidSwapError:
        raise business_error("INVALID_SWAP", "this vehicle cannot be handed over for this reservation") from None
    except VehicleUnavailableError:
        raise business_error("VEHICLE_UNAVAILABLE", "the vehicle is not free until the return") from None
    except FleetError as e:
        raise _fleet_down(e) from e


async def _find(info: Info, confirmation_code: str, customer_id: str) -> models.Reservation | None:
    async with info.context["session_factory"]() as session:
        return await session.scalar(select(models.Reservation).where(
            counter.has_code(confirmation_code), models.Reservation.customer_id == customer_id,
        ))


_CANCELLABLE = (ReservationStatus.CONFIRMED.value, ReservationStatus.PENDING.value)  # P9: a request, too


async def _cancel_confirmed(session_factory, reservation_id: str, customer_id: str, status: str = ReservationStatus.CONFIRMED.value) -> models.Reservation | None:
    """`status` (CONFIRMED or, P9, PENDING) -> CANCELLED for this customer's row only, as it is now; None when no row matched (gone,
    not theirs, or raced: a request the host accepted meanwhile is not cancelled by a cancel that read it PENDING)."""
    async with session_factory() as session:
        row = await session.scalar(
            update(models.Reservation)
            .where(models.Reservation.id == reservation_id, models.Reservation.customer_id == customer_id,
                   models.Reservation.status == status)
            .values(status=ReservationStatus.CANCELLED.value, payment_pending=models.Reservation.authorization_key.is_not(None)).returning(models.Reservation)
        )
        await session.commit()
    return row


def _quote(vehicle_id: str, pickup_at: datetime, return_at: datetime, p: pricing.Price,
           pickup_location_id: str, dropoff_location_id: str) -> Quote:
    return Quote(
        vehicle=Vehicle(id=strawberry.ID(vehicle_id)), pickup_at=pickup_at, return_at=return_at, days=p.days,
        daily_rate_cents=p.daily_rate_cents, subtotal_cents=p.subtotal_cents, tax_cents=p.tax_cents, total_cents=p.total_cents,
        line_items=LineItem.list_of(p.items), pickup_location=_location(pickup_location_id), dropoff_location=_location(dropoff_location_id),
    )


def _no_vehicle_of_class(vehicle_class: VehicleClass) -> GraphQLError:
    return business_error("CLASS_UNAVAILABLE", f"no {vehicle_class.value} is free at this location for that time")


def _cannot_change() -> GraphQLError:
    return business_error("CANNOT_CHANGE", "only a confirmed reservation before pickup can be changed")


async def _changeable(info: Info, confirmation_code: str, pickup_at: datetime, return_at: datetime) -> tuple[models.Reservation, datetime, datetime]:
    """What quoteChange and changeReservationDates check first, in the contract's order; the times come back in whole seconds."""
    customer_id = signed_in(info)
    pickup_at, return_at = _whole_seconds(pickup_at), _whole_seconds(return_at)
    _check_times(info, pickup_at, return_at)
    row = await _find(info, confirmation_code, customer_id)
    if row is None:
        raise business_error("RESERVATION_NOT_FOUND", f"no reservation '{confirmation_code}'")
    if row.status != ReservationStatus.CONFIRMED.value or info.context["clock"]() >= row.pickup_at:
        raise _cannot_change()
    # P9, PR #15 round 5 (card PR15-R5-1 = A): the host approves every booking of this vehicle and has not seen the new dates
    if row.host_id and not (await _vehicle_offer(info, row.vehicle_id)).instant_book:
        raise _cannot_change()
    return row, pickup_at, return_at


def _new_price(row: models.Reservation, pickup_at: datetime, return_at: datetime) -> pricing.Price:
    """The price for other dates: the daily rate (card D2 of P6), the options and the fees as they were booked."""
    options = {i.option_code: i.quantity for i in row.items if i.kind == "OPTION"}
    fees = {i.kind: i.amount_cents for i in row.items}
    return pricing.quote(row.daily_rate_cents, pickup_at, return_at, options=options, airport_fee_cents=fees.get("AIRPORT_FEE", 0),
                         one_way_fee_cents=fees.get("ONE_WAY_FEE", 0))


def _check_expected(expected_total_cents: int | None, price: pricing.Price) -> None:
    """Card P6-C1: the customer has seen another total."""
    if expected_total_cents not in (None, price.total_cents):
        raise business_error("PRICE_CHANGED", "the price has changed", totalCents=price.total_cents)


@strawberry.type
class Query:
    @strawberry.field(description=(
        "Price for renting one vehicle for a time range. Reads only; holds nothing.\n"
        "P7: dropoffLocationId left out, null or the vehicle's own location is no one-way rental."
    ))
    async def quote(self, info: Info, vehicle_id: strawberry.ID, pickup_at: DateTime, return_at: DateTime,
                    options: list[OptionInput] | None = None, dropoff_location_id: strawberry.ID | None = None) -> Quote:
        wanted = Wanted.checked(info, pickup_at, return_at, options, dropoff_location_id)
        offer = await _vehicle_offer(info, vehicle_id)
        _check_host_rules(info, offer, wanted, info.context.get("customer_id"), booking=False)
        try:
            await wanted.check_dropoff(info, offer.location_id)
        except FleetError as e:
            raise _fleet_down(e) from e
        return wanted.quote(offer)

    @strawberry.field(description=(
        "P6: price for renting any vehicle of a class at a location (fleet's ClassOffer.dailyRateCents). Reads only; holds nothing.\n"
        "vehicle is the example of the offer, not a promise. P7: for a one-way rental, the example can be rented one way then."
    ))
    async def quote_class(self, info: Info, location_id: strawberry.ID, vehicle_class: VehicleClass, pickup_at: DateTime, return_at: DateTime,
                          options: list[OptionInput] | None = None, dropoff_location_id: strawberry.ID | None = None) -> Quote:
        wanted = Wanted.checked(info, pickup_at, return_at, options, dropoff_location_id)
        try:
            await wanted.check_dropoff(info, location_id)
            return wanted.quote(await info.context["fleet"].get_class_offer(
                location_id, vehicle_class.value, wanted.pickup_at, wanted.return_at, dropoff_location_id=wanted.one_way_to(location_id)))
        except ClassUnavailableError:
            raise _no_vehicle_of_class(vehicle_class) from None
        except FleetError as e:
            raise _fleet_down(e) from e

    @strawberry.field(description=(
        "P6: what one of the signed-in customer's reservations would cost with other dates: its own dailyRateCents for the new days.\n"
        "P7: the discount and the options follow the new days too; the one-way fee and the airport fee stay as they were booked.\n"
        "Reads only; it does not say whether the vehicle is free."
    ))
    async def quote_change(self, info: Info, confirmation_code: str, pickup_at: DateTime, return_at: DateTime) -> Quote:
        row, pickup_at, return_at = await _changeable(info, confirmation_code, pickup_at, return_at)
        pickup = row.pickup_location_id or (await _vehicle_offer(info, row.vehicle_id)).location_id  # from before P7: not known
        return _quote(row.vehicle_id, pickup_at, return_at, _new_price(row, pickup_at, return_at), pickup, row.dropoff_location_id or pickup)

    @strawberry.field(description="P7: what can be added to a rental, in a fixed order.")
    async def rental_options(self) -> list[RentalOption]:
        return [RentalOption(code=o.code, name=o.name, daily_price_cents=o.daily_price_cents, max_quantity=o.max_quantity) for o in pricing.OPTIONS]

    @strawberry.field(description="The signed-in customer's reservations, newest first (by createdAt, then id).")
    async def reservations(self, info: Info) -> list[Reservation]:
        return await _list(info, models.Reservation.customer_id == signed_in(info))

    @strawberry.field(description="One of the signed-in customer's reservations, or null when the code is unknown or belongs to somebody else.")
    async def reservation(self, info: Info, confirmation_code: str) -> Reservation | None:
        row = await _find(info, confirmation_code, signed_in(info))
        return Reservation.from_model(row) if row else None

    @strawberry.field(description=(
        "Staff only (P5): any customer's reservations at every location, newest first (by createdAt, then id). Give exactly one\n"
        "argument. The email is trimmed and lowercased; an unknown code or email gives an empty list."
    ))
    async def staff_reservations(self, info: Info, confirmation_code: str | None = None, email: str | None = None) -> list[Reservation]:
        staff_only(info)
        if (confirmation_code is None) == (email is None):
            raise business_error("BAD_USER_INPUT", "give a confirmation code or an email, not both")
        if email is None:
            return await _list(info, counter.has_code(confirmation_code))
        try:
            customer = await info.context["users"].find_by_email(email)
        except UserServiceError as e:
            raise _users_down(e) from e
        return await _list(info, models.Reservation.customer_id == customer.id) if customer else []


@strawberry.type
class Mutation:
    @strawberry.mutation(description=(
        "Books the vehicle for [pickupAt, returnAt) for the signed-in customer. The price is the quote for the same arguments.\n"
        "P7: totalCents is authorized on paymentMethod, TEST_APPROVED when it is left out or null.\n"
        "expectedTotalCents is the total the customer saw: another price is PRICE_CHANGED. Left out or null: not checked."
    ))
    async def create_reservation(self, info: Info, vehicle_id: strawberry.ID, pickup_at: DateTime, return_at: DateTime,
                                 options: list[OptionInput] | None = None, dropoff_location_id: strawberry.ID | None = None,
                                 payment_method: PaymentMethod | None = None, expected_total_cents: int | None = None) -> Reservation:

        async def take_hold(wanted: Wanted, reservation_id: str, confirmation_code: str, stop_at: float) -> Offer:
            offer = await _vehicle_offer(info, vehicle_id, stop_at - time.monotonic())  # steps 2 and 3
            _check_host_rules(info, offer, wanted, customer_id, booking=True)
            await wanted.check_dropoff(info, offer.location_id, stop_at - time.monotonic())
            try:
                await info.context["fleet"].create_hold(
                    vehicle_id, wanted.pickup_at, wanted.return_at, reservation_id, stop_at - time.monotonic(),  # step 5
                    confirmation_code=confirmation_code, location_id=offer.location_id, dropoff_location_id=wanted.one_way_to(offer.location_id))
            except VehicleUnavailableError:
                raise business_error("VEHICLE_UNAVAILABLE", "the vehicle is not free for that time") from None
            except VehicleNotFoundError:
                raise business_error("VEHICLE_NOT_FOUND", f"vehicle '{vehicle_id}' does not exist") from None
            if not offer.owner_id:
                return offer
            # P9, PR #15 finding 1: the host may have changed the offer (instantBook) between the read and the hold. Read it again
            # now that the hold is written: a change from before the hold counts, a change after it is too late for this booking.
            try:
                offer = await _vehicle_offer(info, vehicle_id, stop_at - time.monotonic())
                _check_host_rules(info, offer, wanted, customer_id, booking=True)
            except Exception:
                await changes.release(info.context["fleet"], reservation_id)
                raise
            return offer

        customer_id = signed_in(info)  # before any input check or call to fleet
        return await _book(info, customer_id, Wanted.checked(info, pickup_at, return_at, options, dropoff_location_id), take_hold, expected_total_cents, payment_method)

    @strawberry.mutation(description=(
        "P6: books \"this class at this location\" for the signed-in customer. A free vehicle is assigned and held at once (the one\n"
        "with the lowest id); Staff may swap it at pick-up. The price is the quoteClass for the same arguments.\n"
        "P7: paymentMethod and expectedTotalCents as in createReservation."
    ))
    async def create_class_reservation(self, info: Info, location_id: strawberry.ID, vehicle_class: VehicleClass, pickup_at: DateTime,
                                       return_at: DateTime, options: list[OptionInput] | None = None,
                                       dropoff_location_id: strawberry.ID | None = None,
                                       payment_method: PaymentMethod | None = None, expected_total_cents: int | None = None) -> Reservation:

        async def take_hold(wanted: Wanted, reservation_id: str, confirmation_code: str, stop_at: float) -> Offer:
            await wanted.check_dropoff(info, location_id, stop_at - time.monotonic())
            try:
                return await info.context["fleet"].create_class_hold(
                    location_id, vehicle_class.value, wanted.pickup_at, wanted.return_at, reservation_id, stop_at - time.monotonic(),
                    confirmation_code=confirmation_code, dropoff_location_id=wanted.one_way_to(location_id))
            except ClassUnavailableError:
                raise _no_vehicle_of_class(vehicle_class) from None

        customer_id = signed_in(info)
        return await _book(info, customer_id, Wanted.checked(info, pickup_at, return_at, options, dropoff_location_id), take_hold, expected_total_cents, payment_method,
                           vehicle_class.value)

    @strawberry.mutation(description=(
        "P6: moves a CONFIRMED reservation of the signed-in customer to other dates, on the same vehicle. The confirmation code and\n"
        "dailyRateCents stay; days, subtotalCents, taxCents and totalCents follow the new dates. The old dates are free again.\n"
        "The new dates may overlap the old ones. P7: lineItems as in quoteChange; the new total is authorized on the same card;\n"
        "expectedTotalCents as in createReservation."
    ))
    async def change_reservation_dates(self, info: Info, confirmation_code: str, pickup_at: DateTime, return_at: DateTime,
                                       expected_total_cents: int | None = None) -> Reservation:
        began = time.monotonic()  # before the first read: it may wait for a connection, too
        row, pickup_at, return_at = await _changeable(info, confirmation_code, pickup_at, return_at)
        stop_at = began + CREATE_CALLS_SECONDS
        await _check_licence(info, row.customer_id, pickup_at, stop_at - time.monotonic())
        p = _new_price(row, pickup_at, return_at)
        _check_expected(expected_total_cents, p)

        async def still_instant() -> None:
            # P9, PR #15 round 6: the host may have turned instantBook off since `_changeable` read it. Read it again now that the
            # new hold is written, as createReservation does: a change from before the hold counts, and the old hold stays.
            if row.host_id and not (await _vehicle_offer(info, row.vehicle_id, stop_at - time.monotonic())).instant_book:
                raise _cannot_change()

        try:
            changed = await changes.replace_hold(
                info.context["session_factory"], info.context["fleet"], row, row.vehicle_id, pickup_at, return_at, stop_at, began + CHANGE_SECONDS,
                pickup_at=pickup_at, return_at=return_at, **models.price_columns(p), line_items=models.line_items(p), payments=info.context["payments"], still_allowed=lambda: info.context["clock"]() < row.pickup_at,
                held=still_instant)
        except (VehicleUnavailableError, VehicleNotFoundError):
            now = await _find(info, confirmation_code, row.customer_id)
            if now is None or now.status != ReservationStatus.CONFIRMED.value:  # cancelled or handed over meanwhile: its old hold is gone
                raise _cannot_change() from None
            raise business_error("VEHICLE_UNAVAILABLE", "the vehicle is not free for the new time") from None
        except FleetError as e:
            raise _fleet_down(e) from e
        except (DeclinedError, PaymentError) as e:
            raise _not_paid(e) from e
        if changed is None:  # cancelled, handed over or changed at the same moment
            raise _cannot_change()
        return Reservation.from_model(changed)

    @strawberry.mutation(description="CONFIRMED -> CANCELLED, and the vehicle is free again for that time range. P9: PENDING -> CANCELLED too.")
    async def cancel_reservation(self, info: Info, confirmation_code: str) -> Reservation:
        customer_id = signed_in(info)
        row = await _find(info, confirmation_code, customer_id)
        if row is None:
            raise business_error("RESERVATION_NOT_FOUND", f"no reservation '{confirmation_code}'")
        if row.status not in _CANCELLABLE or info.context["clock"]() >= row.pickup_at:
            raise business_error("CANNOT_CANCEL", "only a confirmed reservation before pickup can be cancelled")
        # Design Doc 4.4: commit CANCELLED first, then release the hold.
        row = await _cancel_confirmed(info.context["session_factory"], row.id, customer_id, row.status)
        if row is None:  # a concurrent cancel won
            raise business_error("CANNOT_CANCEL", "only a confirmed reservation before pickup can be cancelled")
        fleet = info.context["fleet"]
        # The hold and the authorization as they are now: the dates may have changed meanwhile (P6). The cancel is committed and cannot be
        # repeated: a hold that stays is an orphan for the hourly clean-up, the authorization is given back within a minute (pending.py).
        _, row = await asyncio.gather(changes.release(fleet, row.hold), pending.settle(info.context["session_factory"], fleet, info.context["payments"], row))
        return Reservation.from_model(row)

    @strawberry.mutation(description=(
        "Staff only (P5): CONFIRMED -> ACTIVE. Fuel is in eighths of a tank, 0 to 8. The pick-up time is not checked.\n"
        "P6: vehicleId hands over another vehicle instead. Only for a reservation booked by class; the vehicle must have the same\n"
        "class and location and be free for the whole [pickupAt, returnAt) (P7, one-way: without an end). The assigned vehicle's own id, or null, is no swap.\n"
        "The price does not change."
    ))
    async def pick_up(self, info: Info, confirmation_code: str, odometer: int, fuel: int, vehicle_id: strawberry.ID | None = None) -> Reservation:
        await hands_over(info, confirmation_code)
        now = _whole_seconds(info.context["clock"]())
        return await _at_the_counter(
            confirmation_code, counter.pick_up(info.context["session_factory"], confirmation_code, odometer, fuel, now, info.context["fleet"], vehicle_id))

    @strawberry.mutation(description=(
        "Staff only (P5): ACTIVE -> COMPLETED; fixes the late fee and the final total.\n"
        "P7: captures the final total, and a one-way rental's vehicle belongs to the drop-off location now."
    ))
    async def return_vehicle(self, info: Info, confirmation_code: str, odometer: int, fuel: int) -> Reservation:
        await hands_over(info, confirmation_code)
        now = _whole_seconds(info.context["clock"]())
        sessions, fleet = info.context["session_factory"], info.context["fleet"]

        async def back() -> models.Reservation:
            row = await counter.return_vehicle(sessions, confirmation_code, odometer, fuel, now)
            if not row.move_pending:  # card P10-L1: the vehicle is back, so its hold ends now, not at returnAt; one-way: after the move (pending.py)
                await changes.release(fleet, row.hold)
            return await pending.settle(sessions, fleet, info.context["payments"], row)

        return await _at_the_counter(confirmation_code, back())

    @strawberry.mutation(description=(
        "Staff only (P5): every CONFIRMED reservation whose pickupAt is more than NO_SHOW_GRACE_HOURS (default 24) ago becomes\n"
        "NO_SHOW and its vehicle is free again. Returns how many this call marked."
    ))
    async def mark_no_shows(self, info: Info) -> int:
        staff_only(info)
        ctx = info.context
        return await no_show.mark_no_shows(ctx["session_factory"], ctx["fleet"], ctx["payments"], ctx["clock"](), ctx["no_show_grace"])


async def _book(info: Info, customer_id: str, wanted: Wanted, take_hold: Callable[[Wanted, str, str, float], Awaitable[Offer]],
                expected_total_cents: int | None, payment_method: PaymentMethod | None, booked_class: str | None = None) -> Reservation:
    """Design Doc 4.2 and 4.4: hold first, then the row; a hold may outlive a reservation, never the reverse. `take_hold` gets the
    reservation's id, its confirmation code and the time.monotonic() to be done by; it answers what it has held.
    P7: the authorization comes between the two, by the same rule."""
    began = time.monotonic()
    stop_at = began + CREATE_CALLS_SECONDS  # shared: a slow call leaves less for the next, never for the commit
    await _check_licence(info, customer_id, wanted.pickup_at, stop_at - time.monotonic())
    reservation_id = str(uuid.uuid4())  # step 4: the id exists before the hold, so the hold can be retried
    confirmation_code = new_confirmation_code()
    fleet = info.context["fleet"]
    try:
        offer = await take_hold(wanted, reservation_id, confirmation_code, stop_at)
    except FleetError as e:
        if isinstance(e, FleetUnreachableError):  # no answer: fleet may have written the hold all the same
            with contextlib.suppress(FleetError):
                await fleet.release_hold(reservation_id, UNDO_SECONDS)
        raise _fleet_down(e) from e
    payments, card, authorization, authorized = info.context["payments"], (payment_method or PaymentMethod.TEST_APPROVED).value, f"{reservation_id}:auth:1", False
    try:
        price = wanted.price(offer)
        _check_expected(expected_total_cents, price)
        try:
            await changes.authorize(payments, authorization, reservation_id, price.total_cents, card, changes.AUTHORIZE_SECONDS)
        except (DeclinedError, PaymentError) as e:
            raise _not_paid(e) from e
        authorized = True
        now = info.context["clock"]()
        request = bool(offer.owner_id) and not offer.instant_book  # P9: waits for the host, held and authorized already (cards D3, D4)
        row = await _insert(info, models.Reservation(  # step 6
            id=reservation_id, confirmation_code=confirmation_code, vehicle_id=offer.vehicle_id, customer_id=customer_id,
            pickup_at=wanted.pickup_at, return_at=wanted.return_at,
            status=(ReservationStatus.PENDING if request else ReservationStatus.CONFIRMED).value, **models.price_columns(price),
            expires_at=min(_whole_seconds(now) + REQUEST_HOURS, wanted.pickup_at - ANSWER_BEFORE_PICKUP) if request else None,
            created_at=now, booked_class=booked_class, line_items=models.line_items(price),
            pickup_location_id=offer.location_id, dropoff_location_id=wanted.one_way_to(offer.location_id) or offer.location_id,
            payment_method=card, authorization_key=authorization, host_id=offer.owner_id or None,
            pickup_address=offer.pickup_address or None,
        ), began + CREATE_SECONDS)
    except Exception:
        # What cannot be undone now is an orphan for the clean-up, never a double booking.
        await asyncio.gather(changes.release(fleet, reservation_id), *([changes.void(payments, authorization, reservation_id)] if authorized else []))
        raise
    return Reservation.from_model(row)


async def _insert(info: Info, row: models.Reservation, stop_at: float) -> models.Reservation:
    """Insert the CONFIRMED row; a confirmation code that is already taken is drawn again, and the hold is told (fleet names it
    to an Admin whose maintenance is refused). Nothing is committed after `stop_at`."""
    for attempt in range(1, CODE_ATTEMPTS + 1):
        async with info.context["session_factory"]() as session:
            session.add(row)
            try:
                await session.flush()  # waits for a connection and for the write lock
                await commit_by(session, stop_at, "booked")
                return row
            except IntegrityError:
                if attempt == CODE_ATTEMPTS:
                    raise
        for part in (row, *row.line_items):
            make_transient(part)  # the next session inserts it again
        row.confirmation_code = new_confirmation_code()
        try:
            await info.context["fleet"].create_hold(row.vehicle_id, row.pickup_at, row.return_at, row.id, UNDO_SECONDS,
                                                    confirmation_code=row.confirmation_code, dropoff_location_id=row.one_way_to)
        except FleetError as e:
            raise _fleet_down(e) from e
    raise AssertionError("unreachable")


async def _as_host(info: Info, confirmation_code: str) -> models.Reservation:
    """P9, host operations: UNAUTHENTICATED, then RESERVATION_NOT_FOUND unless it is on one of the signed-in user's vehicles."""
    who = signed_in(info)
    async with info.context["session_factory"]() as session:
        row = await session.scalar(select(models.Reservation).where(counter.has_code(confirmation_code), models.Reservation.host_id == who))
    if row is None:
        raise business_error("RESERVATION_NOT_FOUND", f"no reservation '{confirmation_code}'")
    return row


async def _host_changes(info: Info, row: models.Reservation, before: str, after: str, **values) -> models.Reservation | None:
    """One conditional update (P9 Plan section 2): `before` -> `after`, as the row is now; None when another change won.
    From PENDING, only before expiresAt: the time decides, not the job. The time is read once the write lock is there (PR #15 round 4)."""
    async with info.context["session_factory"]() as session:
        # a write that changes nothing: waits for a connection and the write lock (the row lock on Postgres), so the time below is read after the wait
        await session.execute(update(models.Reservation).where(models.Reservation.id == row.id).values(status=models.Reservation.status))
        now = info.context["clock"]()
        when = models.Reservation.expires_at > now if before == ReservationStatus.PENDING.value else models.Reservation.pickup_at > now
        changed = await session.scalar(update(models.Reservation).where(models.Reservation.id == row.id, models.Reservation.status == before, when)
                                       .values(status=after, **values).returning(models.Reservation))
        await session.commit()
    return changed


async def _let_go(info: Info, row: models.Reservation) -> Reservation:
    """The status is committed: release the hold and give the authorization back, as cancelReservation does (Design Doc 4.4)."""
    fleet = info.context["fleet"]
    _, row = await asyncio.gather(changes.release(fleet, row.hold), pending.settle(info.context["session_factory"], fleet, info.context["payments"], row))
    return Reservation.from_model(row)


def _cannot_accept() -> GraphQLError:
    return business_error("CANNOT_ACCEPT", "only a request that has not expired can be answered")


@strawberry.type(name="Query")
class HostQuery(Query):
    @strawberry.field(description="P9: the reservations on the signed-in user's own vehicles, newest first (by createdAt, then id).")
    async def host_reservations(self, info: Info) -> list[Reservation]:
        return await _list(info, models.Reservation.host_id == signed_in(info))

    @strawberry.field(description="P10: the signed-in user's earnings as a host, one row per returned reservation of their vehicles, newest return first.")
    async def host_earnings(self, info: Info) -> list[HostEarning]:
        host_id = signed_in(info)
        earned, page = [], ""
        try:
            while True:  # the ledger's pages, newest capture first; booking's rows are read page by page (at most 500 ids in one statement)
                shares, page = await info.context["payments"].host_earnings(host_id, page)
                if shares:
                    stmt = select(models.Reservation).where(models.Reservation.id.in_({s.reservation_id for s in shares}), models.Reservation.host_id == host_id)
                    async with info.context["session_factory"]() as session:
                        rows = {r.id: r for r in (await session.scalars(stmt)).all()}
                    earned += [HostEarning(reservation=Reservation.from_model(rows[s.reservation_id]), returned_at=rows[s.reservation_id].returned_at,
                                           base_cents=s.platform_fee_cents + s.host_earning_cents, platform_fee_cents=s.platform_fee_cents,
                                           earning_cents=s.host_earning_cents) for s in shares if s.reservation_id in rows]
                if not page:
                    break
        except PaymentError as e:  # no code, as when fleet is down: the earnings are only in the ledger
            raise GraphQLError(f"payment-service could not list the earnings: {e}") from None
        return sorted(earned, key=lambda e: (e.returned_at, e.reservation.id), reverse=True)


@strawberry.type(name="Mutation")
class HostMutation(Mutation):
    @strawberry.mutation(description="P9, the host: PENDING -> CONFIRMED, before expiresAt. The vehicle is already held, so it is still free.")
    async def accept_reservation(self, info: Info, confirmation_code: str) -> Reservation:
        row = await _host_changes(info, await _as_host(info, confirmation_code), ReservationStatus.PENDING.value, ReservationStatus.CONFIRMED.value)
        if row is None:
            raise _cannot_accept()
        return Reservation.from_model(row)

    @strawberry.mutation(description="P9, the host: PENDING -> DECLINED, before expiresAt. The vehicle is free again and the authorization given back.")
    async def decline_reservation(self, info: Info, confirmation_code: str) -> Reservation:
        row = await _host_changes(info, await _as_host(info, confirmation_code), ReservationStatus.PENDING.value, ReservationStatus.DECLINED.value,
                                  payment_pending=models.Reservation.authorization_key.is_not(None))
        if row is None:
            raise _cannot_accept()
        return await _let_go(info, row)

    @strawberry.mutation(description=(
        "P9, the host (card D7): CONFIRMED -> CANCELLED before pickupAt, as cancelReservation does it for the customer: the vehicle is free\n"
        "again and the authorization given back in full. cancelledByHost is true."
    ))
    async def host_cancel_reservation(self, info: Info, confirmation_code: str) -> Reservation:
        row = await _host_changes(info, await _as_host(info, confirmation_code), ReservationStatus.CONFIRMED.value, ReservationStatus.CANCELLED.value,
                                  cancelled_by_host=True, payment_pending=models.Reservation.authorization_key.is_not(None))
        if row is None:
            raise business_error("CANNOT_CANCEL", "only a confirmed reservation before pickup can be cancelled")
        return await _let_go(info, row)


@strawberry.type(name="Mutation")
class ReviewMutation(HostMutation):
    @strawberry.mutation(description=(
        "P10: the customer (about the vehicle and its host) or the host (about the customer) of a COMPLETED reservation, within 14 days of\n"
        "returnedAt (card D5). Once per side; it cannot be changed (card D4); of two at the same time exactly one is saved."))
    async def submit_review(self, info: Info, confirmation_code: str, stars: int, text: str | None = None) -> Review:
        who = signed_in(info)
        try:
            text = reviews.clean_text(stars, text)
        except reviews.InvalidReviewError:
            raise business_error("INVALID_REVIEW", "stars are 1 to 5; the text is at most 1000 characters, without control characters") from None
        async with info.context["session_factory"]() as session:
            row = await session.scalar(select(models.Reservation).where(
                counter.has_code(confirmation_code), (models.Reservation.customer_id == who) | (models.Reservation.host_id == who)))
            if row is None:
                raise business_error("RESERVATION_NOT_FOUND", f"no reservation '{confirmation_code}'")
            now = info.context["clock"]()
            if row.status != ReservationStatus.COMPLETED.value or reviews.window_closed(row.returned_at, now):
                raise business_error("CANNOT_REVIEW", "only a completed trip, within 14 days of the return, can be reviewed")
            role = ReviewRole.CUSTOMER if row.customer_id == who else ReviewRole.HOST
            review = models.Review(reservation_id=row.id, author_role=role.value, author_id=who, stars=stars, text=text, created_at=now)
            session.add(review)
            try:
                await session.commit()  # the unique constraint decides between two at once
            except IntegrityError:
                raise business_error("ALREADY_REVIEWED", "this side has reviewed this reservation already") from None
            both = await reviews.of_reservation(session, row.id)
        info.context.pop("reviews_loader", None)  # a later field of this request reads the new review
        return Review.from_model(review, reviews.is_public(review, both, row.host_id, row.returned_at, now))

    @strawberry.mutation(description="P10, ADMIN only (card D4): the review is never public again and no average counts it. Hiding it again changes nothing.")
    async def hide_review(self, info: Info, review_id: strawberry.ID) -> Review:
        signed_in(info)
        if not info.context.get("is_admin"):
            raise business_error("FORBIDDEN", "only an admin can hide a review")
        review_id = parse_id(review_id)
        async with info.context["session_factory"]() as session:
            review = None if review_id is None else await session.get(models.Review, review_id)
            if review is None:
                raise business_error("REVIEW_NOT_FOUND", "no such review")
            review.hidden = True
            await session.commit()
        info.context.pop("reviews_loader", None)
        return Review.from_model(review, public=False)


schema = Schema(query=HostQuery, mutation=ReviewMutation, types=[Vehicle], config=StrawberryConfig(scalar_map=SCALAR_MAP))
