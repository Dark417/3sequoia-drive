"""P10-F1-T1: the rules of a review's text and the one rule of "public" (booking_service/reviews.py)."""
from datetime import datetime, timedelta, timezone

import pytest

from booking_service import reviews
from booking_service.models import Review

RETURNED = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


def review(role: str, hidden: bool = False) -> Review:
    return Review(author_role=role, author_id="1", stars=4, text=None, created_at=RETURNED, hidden=hidden)


@pytest.mark.parametrize("stars, text", [(0, None), (6, None), (5, "x" * 1001), (5, "a\u0000b"), (5, "a\u007fb"), (5, "a\u009fb"), (5, "\ud800"), (5, "a\nb")])
def test_broken_rules(stars, text):
    with pytest.raises(reviews.InvalidReviewError):
        reviews.clean_text(stars, text)


@pytest.mark.parametrize("text, saved", [(None, None), ("   ", None), ("  ok  ", "ok"), ("\u00a0ok\u00a0", "\u00a0ok\u00a0"), ("🚗" * 1000, "🚗" * 1000),
                                         (" " + "x" * 1000 + " ", "x" * 1000)])
def test_saved_text(text, saved):
    assert reviews.clean_text(1, text) == saved


def test_public_when_both_wrote_or_after_14_days():
    guest, host = review("CUSTOMER"), review("HOST")
    just = RETURNED + timedelta(hours=1)
    assert not reviews.is_public(guest, [guest], "7", RETURNED, just)
    assert reviews.is_public(guest, [guest, host], "7", RETURNED, just)
    assert not reviews.is_public(guest, [guest], "7", RETURNED, RETURNED + reviews.WINDOW - timedelta(seconds=1))
    assert reviews.is_public(guest, [guest], "7", RETURNED, RETURNED + reviews.WINDOW)


def test_a_company_vehicle_has_no_host_side_and_hidden_is_never_public():
    guest = review("CUSTOMER")
    assert reviews.is_public(guest, [guest], None, RETURNED, RETURNED)
    hidden = review("CUSTOMER", hidden=True)
    assert not reviews.is_public(hidden, [hidden, review("HOST")], "7", RETURNED, RETURNED + 2 * reviews.WINDOW)
