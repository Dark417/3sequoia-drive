"""P10 reviews: the rules of writing one and the one rule of "public" (contracts/graphql/booking.graphqls, cards D1, D4, D5)."""
import re
from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from booking_service.models import Review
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
    """Card D1: both sides wrote, or 14 days after the return; a company vehicle has no host side. Hidden: never (card D4)."""
    if review.hidden:
        return False
    if host_id is None or window_closed(returned_at, now):
        return True
    return len({r.author_role for r in of_reservation}) == 2


async def of_reservation(session: AsyncSession, reservation_id: str) -> list[Review]:
    """Both sides' reviews, hidden ones too, oldest first (by createdAt, then id)."""
    stmt = select(Review).where(Review.reservation_id == reservation_id).order_by(Review.created_at, Review.id)
    return list((await session.scalars(stmt)).all())
