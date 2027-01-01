"""P10 reviews: the rules of writing one and the one rule of "public" (contracts/graphql/booking.graphqls, cards D1, D4, D5)."""
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from booking_service.models import Reservation, Review
from sequoia_common.ids import is_unicode

WINDOW = timedelta(days=14)  # cards D1 and D5: a lone review is public, and no more can be written, 14 days after the return
MAX_TEXT = 1000  # Unicode code points
_CONTROL = re.compile(r"[\u0000-\u001f\u007f-\u009f]")


class InvalidReviewError(Exception):
    pass


def clean_text(stars: int, text: str | None) -> str | None:
    """The text as it is saved (None: no text); InvalidReviewError when the stars or the text break the rule."""
    if not 1 <= stars <= 5:
        raise InvalidReviewError
    if text is None:
        return None
    if not is_unicode(text) or _CONTROL.search(text):
        raise InvalidReviewError
    text = text.strip(" ")
    if len(text) > MAX_TEXT:
        raise InvalidReviewError
    return text or None


def window_closed(returned_at: datetime | None, now: datetime) -> bool:
    return returned_at is None or now >= returned_at + WINDOW


def is_public(review: Review, of_reservation: Iterable[Review], host_id: str | None, returned_at: datetime | None, now: datetime) -> bool:
    """Card D1: both sides wrote, or 14 days after the return; a company vehicle has no host side. Hidden: never (card D4).
    `_public_review` below is the same rule in SQL: change both together."""
    if review.hidden:
        return False
    if host_id is None or window_closed(returned_at, now):
        return True
    return len({r.author_role for r in of_reservation}) == 2


async def of_reservation(session: AsyncSession, reservation_id: str) -> list[Review]:
    """Both sides' reviews, hidden ones too, oldest first (by createdAt, then id)."""
    stmt = select(Review).where(Review.reservation_id == reservation_id).order_by(Review.created_at, Review.id)
    return list((await session.scalars(stmt)).all())


async def of_reservations(session: AsyncSession, reservation_ids: list[str]) -> list[list[Review]]:
    """of_reservation for many reservations in one query, in the order of `reservation_ids` (a list page asks for each row's reviews)."""
    stmt = select(Review).where(Review.reservation_id.in_(set(reservation_ids))).order_by(Review.created_at, Review.id)
    found: dict[str, list[Review]] = {}
    for review in (await session.scalars(stmt)).all():
        found.setdefault(review.reservation_id, []).append(review)
    return [found.get(rid, []) for rid in reservation_ids]


def _public_review(role: str, now: datetime) -> ColumnElement[bool]:
    """is_public as a WHERE clause, for a `role` side's review joined with its reservation (card D6: computed when read)."""
    other_side = aliased(Review)
    other_wrote = exists().where(other_side.reservation_id == Review.reservation_id, other_side.author_role != role)
    return and_(Review.author_role == role, Review.hidden.is_(False),
                or_(Reservation.host_id.is_(None), Reservation.returned_at.is_(None), Reservation.returned_at <= now - WINDOW, other_wrote))


def _public_customer_review(now: datetime) -> ColumnElement[bool]:
    return _public_review("CUSTOMER", now)


@dataclass(frozen=True)
class Rating:
    rating: float | None  # average stars, half up to one decimal; None: no public review (the UI shows New)
    count: int


def average(total: int, count: int) -> float | None:
    if count == 0:
        return None
    return float((Decimal(total) / Decimal(count)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


async def _ratings_by(session: AsyncSession, key, role: str, keys: list[str], now: datetime) -> list[Rating]:
    stmt = (select(key, func.sum(Review.stars), func.count(Review.id))
            .join(Reservation, Reservation.id == Review.reservation_id)
            .where(key.in_(set(keys)), _public_review(role, now))
            .group_by(key))
    found = {k: (int(total), n) for k, total, n in (await session.execute(stmt)).all()}
    return [Rating(average(*found[k]), found[k][1]) if k in found else Rating(None, 0) for k in keys]


async def ratings(session: AsyncSession, vehicle_ids: list[str], now: datetime) -> list[Rating]:
    """The ratings of many vehicles from their customers' public reviews, in one GROUP BY (card D6), in the order of `vehicle_ids`."""
    return await _ratings_by(session, Reservation.vehicle_id, "CUSTOMER", vehicle_ids, now)


async def customer_ratings(session: AsyncSession, customer_ids: list[str], now: datetime) -> list[Rating]:
    """P10-F3: the ratings of many customers from hosts' public reviews of their trips, in one GROUP BY."""
    return await _ratings_by(session, Reservation.customer_id, "HOST", customer_ids, now)


async def of_vehicle(session: AsyncSession, vehicle_id: str, now: datetime, first: int, after: int | None) -> list[Review]:
    """One page of a vehicle's public customer reviews, newest first (by createdAt, then id); after an unknown id: none."""
    public = and_(Reservation.vehicle_id == vehicle_id, _public_customer_review(now))
    stmt = select(Review).join(Reservation, Reservation.id == Review.reservation_id).where(public)
    if after is not None:
        last = (await session.execute(select(Review.created_at, Review.id).join(Reservation, Reservation.id == Review.reservation_id)
                                      .where(public, Review.id == after))).first()
        if last is None:
            return []
        stmt = stmt.where(or_(Review.created_at < last.created_at, and_(Review.created_at == last.created_at, Review.id < last.id)))
    stmt = stmt.order_by(Review.created_at.desc(), Review.id.desc()).limit(first)
    return list((await session.scalars(stmt)).all())
