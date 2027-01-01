"""P10-F1-T1: the rules of a review's text and the one rule of "public" (booking_service/reviews.py)."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, select

from booking_service import reviews
from booking_service.db import init_db, make_engine, make_session_factory
from booking_service.models import Reservation, Review
from booking_service.payment_client import HostShare
from booking_service.schema import schema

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


# --- P10-F2-T1: ratings on Vehicle, one GROUP BY for many vehicles (card D6) ----------------------------------------------

ENTITIES = 'query($r: [_Any!]!) { _entities(representations: $r) { ... on Vehicle { id rating reviewCount } } }'


@pytest.fixture
async def db(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'booking.db').as_posix()}")
    await init_db(engine)
    yield engine
    await engine.dispose()


async def trip(session, vehicle_id: str, host_id: str | None, *stars_by_role: tuple[str, int], hidden: bool = False, customer: str = "1") -> None:
    rid = str(uuid.uuid4())
    session.add(Reservation(id=rid, confirmation_code=rid[:9], vehicle_id=vehicle_id, customer_id=customer, pickup_at=RETURNED, return_at=RETURNED,
                            status="COMPLETED", days=1, daily_rate_cents=1, subtotal_cents=1, tax_cents=0, total_cents=1, created_at=RETURNED,
                            returned_at=RETURNED, host_id=host_id))
    for role, stars in stars_by_role:
        session.add(Review(reservation_id=rid, author_role=role, author_id="1", stars=stars, text=None, created_at=RETURNED,
                           hidden=hidden and role == "CUSTOMER"))


async def test_twenty_vehicles_are_one_query_and_only_public_reviews_count(db):
    async with make_session_factory(db)() as session:
        await trip(session, "1", None, ("CUSTOMER", 5))                     # company vehicle: public at once
        await trip(session, "1", None, ("CUSTOMER", 4))
        await trip(session, "1", None, ("CUSTOMER", 4))                     # 13 / 3 = 4.33 -> 4.3
        await trip(session, "2", "7", ("CUSTOMER", 2))                      # the host has not written: not public yet
        await trip(session, "3", "7", ("CUSTOMER", 3), ("HOST", 5))         # both wrote: public; the host's stars never count here
        await trip(session, "3", "7", ("CUSTOMER", 1), ("HOST", 5), hidden=True)
        await trip(session, "4", None, ("CUSTOMER", 4))
        await trip(session, "4", None, ("CUSTOMER", 5))                     # 4.5 stays 4.5
        await session.commit()
    selects = []
    event.listen(db.sync_engine, "before_cursor_execute", lambda *a: selects.append(a[2]) if a[2].lstrip().upper().startswith("SELECT") else None)
    ctx = {"session_factory": make_session_factory(db), "clock": lambda: RETURNED + timedelta(hours=1)}
    reps = [{"__typename": "Vehicle", "id": str(n)} for n in range(1, 21)]
    result = await schema.execute(ENTITIES, variable_values={"r": reps}, context_value=ctx)
    assert result.errors is None, result.errors
    got = {v["id"]: (v["rating"], v["reviewCount"]) for v in result.data["_entities"]}
    assert len(selects) == 1, selects
    assert (got["1"], got["2"], got["3"], got["4"], got["20"]) == ((4.3, 3), (None, 0), (3.0, 1), (4.5, 2), (None, 0))
    later = {"session_factory": ctx["session_factory"], "clock": lambda: RETURNED + reviews.WINDOW}  # a new request, a new loader
    result = await schema.execute(ENTITIES, variable_values={"r": [{"__typename": "Vehicle", "id": "2"}]}, context_value=later)
    assert result.data["_entities"] == [{"id": "2", "rating": 2.0, "reviewCount": 1}], "14 days after the return a lone review is public"


def test_average_rounds_half_up():
    assert [reviews.average(*a) for a in ((0, 0), (9, 2), (13, 3), (14, 3), (1, 1))] == [None, 4.5, 4.3, 4.7, 1.0]


PAGE = 'query($r: [_Any!]!, $f: Int, $a: ID) { _entities(representations: $r) { ... on Vehicle { reviews(first: $f, after: $a) { id } } } }'


async def test_reviews_come_newest_first_in_pages(db):
    """The P10 acceptance test of this needs three trips on one vehicle (card P10-L1); the same check here, on rows."""
    async with make_session_factory(db)() as session:
        for _ in range(3):
            await trip(session, "5", None, ("CUSTOMER", 5))
        await trip(session, "5", "7", ("CUSTOMER", 1))  # not public: never on a page
        await session.commit()
        ids = [str(r.id) for r in (await session.scalars(select(Review).where(Review.stars == 5).order_by(Review.id))).all()]
    ctx = {"session_factory": make_session_factory(db), "clock": lambda: RETURNED}

    async def page(**v):
        result = await schema.execute(PAGE, variable_values={"r": [{"__typename": "Vehicle", "id": "5"}], **v}, context_value=ctx)
        return result.errors[0].extensions["code"] if result.errors else [r["id"] for r in result.data["_entities"][0]["reviews"]]

    newest = ids[::-1]  # same createdAt: the higher id is newer
    assert await page() == newest
    assert await page(f=2) == newest[:2]
    assert await page(f=2, a=newest[1]) == newest[2:]
    assert await page(a="999999") == [] and await page(a="x") == []
    assert await page(f=0) == "BAD_USER_INPUT" and await page(f=51) == "BAD_USER_INPUT"


HOST_VIEW = "{ hostReservations { customer { id } customerRating } }"


async def test_the_guest_rating_is_the_host_s_only_and_one_query(db):
    """P10-F3-T1: hosts' public reviews of a customer, seen by the host of the reservation only; 8 rows, one GROUP BY."""
    async with make_session_factory(db)() as session:
        await trip(session, "1", "7", ("CUSTOMER", 5), ("HOST", 3), customer="21")
        await trip(session, "2", "8", ("CUSTOMER", 5), ("HOST", 4), customer="21")   # another host's review counts too: 3.5
        await trip(session, "3", "8", ("HOST", 1), customer="21")                     # the customer has not written: not public yet
        await trip(session, "4", "7", ("CUSTOMER", 2), customer="21")                 # the customer's own stars never count here
        for n in range(4):
            await trip(session, str(10 + n), "7", customer=str(30 + n))                # new customers: null
        await session.commit()
    selects = []
    event.listen(db.sync_engine, "before_cursor_execute", lambda *a: selects.append(a[2]) if "FROM reviews" in a[2] else None)
    ctx = {"session_factory": make_session_factory(db), "clock": lambda: RETURNED + timedelta(hours=1), "customer_id": "7"}
    result = await schema.execute(HOST_VIEW, context_value=ctx)
    assert result.errors is None, result.errors
    got = sorted((r["customer"]["id"], r["customerRating"]) for r in result.data["hostReservations"])
    assert got == [("21", 3.5), ("21", 3.5), ("30", None), ("31", None), ("32", None), ("33", None)]
    assert len(selects) == 1, selects
    guest = {**ctx, "customer_id": "21"}
    result = await schema.execute('{ reservations { customerRating } }', context_value=guest)
    assert result.errors is None and {r["customerRating"] for r in result.data["reservations"]} == {None}, "not for the customer"


BOTH_FIELDS = "{ hostReservations { customer { id } myReview { stars } reviews { authorRole stars } } }"


async def test_the_reviews_of_a_list_of_reservations_are_one_query(db):
    """Fix #16 round 2 finding 1: `myReview` and `reviews` of every reservation of a list share one query."""
    async with make_session_factory(db)() as session:
        await trip(session, "1", "7", ("CUSTOMER", 5), ("HOST", 3), customer="21")   # both wrote: both public
        await trip(session, "2", "7", ("HOST", 4), customer="22")                     # the host's own, not public yet
        await trip(session, "3", "7", ("CUSTOMER", 2), customer="23")                 # the customer's, not public yet: the host sees none
        for n in range(5):
            await trip(session, str(10 + n), "7", customer=str(30 + n))                # no review
        await session.commit()
    selects = []
    event.listen(db.sync_engine, "before_cursor_execute", lambda *a: selects.append(a[2]) if "FROM reviews" in a[2] else None)
    ctx = {"session_factory": make_session_factory(db), "clock": lambda: RETURNED + timedelta(hours=1), "customer_id": "7"}
    result = await schema.execute(BOTH_FIELDS, context_value=ctx)
    assert result.errors is None, result.errors
    got = {r["customer"]["id"]: (r["myReview"], r["reviews"]) for r in result.data["hostReservations"]}
    assert got["21"] == ({"stars": 3}, [{"authorRole": "CUSTOMER", "stars": 5}, {"authorRole": "HOST", "stars": 3}])
    assert got["22"] == ({"stars": 4}, []) and got["23"] == (None, []) and got["30"] == (None, [])
    assert len(selects) == 1, selects


# --- review of the merged PR #16, finding 1: a host's earnings are read per ledger page ------------------------------------

EARNINGS = "{ hostEarnings { reservation { id } returnedAt baseCents platformFeeCents earningCents } }"


class PagedPayments:
    """The ledger as payment-service answers it: pages of at most 500 shares, newest capture first."""

    def __init__(self, ids):
        self.ids = ids

    async def host_earnings(self, host_id, page):
        start = int(page or 0)
        found = [HostShare(rid, 2, 8) for rid in self.ids[start:start + 500]]
        return found, str(start + 500) if start + 500 < len(self.ids) else ""


async def test_a_host_with_more_reservations_than_one_statement_takes_still_sees_the_earnings(db):
    """SQLite takes 32,766 values in one statement: every id of the ledger in one IN failed from there on."""
    async with make_session_factory(db)() as session:
        for n, day in ((1, 3), (2, 1), (3, 2)):
            session.add(Reservation(id=f"mine-{n}", confirmation_code=f"MINE{n}", vehicle_id="1", customer_id="1", pickup_at=RETURNED, return_at=RETURNED,
                                    status="COMPLETED", days=1, daily_rate_cents=1, subtotal_cents=1, tax_cents=0, total_cents=1, created_at=RETURNED,
                                    returned_at=RETURNED + timedelta(days=day), host_id="7"))
        await session.commit()
    ids = [f"gone-{n}" for n in range(33_000)]  # the ledger knows them, booking does not: left out, as before
    ids[0], ids[499], ids[32_999] = "mine-2", "mine-1", "mine-3"  # the first page, its last row, the last page
    selects = []
    event.listen(db.sync_engine, "before_cursor_execute", lambda *a: selects.append(len(a[3])) if "FROM reservations" in a[2] else None)
    ctx = {"session_factory": make_session_factory(db), "clock": lambda: RETURNED, "customer_id": "7", "payments": PagedPayments(ids)}
    result = await schema.execute(EARNINGS, context_value=ctx)
    assert result.errors is None, result.errors
    assert [(e["reservation"]["id"], e["baseCents"]) for e in result.data["hostEarnings"]] == [("mine-1", 10), ("mine-3", 10), ("mine-2", 10)], "newest return first"
    assert len(selects) == 66 and max(selects) <= 501, "one statement per ledger page, at most its 500 ids and the host"
