"""P10 exit criteria, reviews and host earnings (Requirements F8.5, F8.6; docs/proposals/P10 Plan.md, every card = its recommended
option; contracts/graphql/booking.graphqls, contracts/proto/payment/v1/payment.proto). Through graphql-gateway, as several accounts.

Every vehicle a test lists is retired when the test ends: the locked tests of P0 to P9 count on the catalogue.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from conftest import new_customer, set_time

HOUR, DAY = timedelta(hours=1), timedelta(days=1)

LIST = "mutation($i: HostVehicleInput!) { listMyVehicle(input: $i) { id } }"
RETIRE = "mutation($v: ID!) { retireMyVehicle(id: $v) { id } }"
PROFILE = "mutation($i: ProfileInput!) { updateProfile(input: $i) { id displayName } }"
CREATE = ("mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) "
          "{ confirmationCode status subtotalCents } }")
CANCEL = "mutation($n: String!) { cancelReservation(confirmationCode: $n) { status } }"
PICK_UP = "mutation($n: String!) { pickUp(confirmationCode: $n, odometer: 100, fuel: 8) { status } }"
RETURN = "mutation($n: String!) { returnVehicle(confirmationCode: $n, odometer: 250, fuel: 8) { status subtotalCents lateFeeCents } }"

REVIEW_FIELDS = " id authorRole author { id displayName } stars text createdAt public "
SUBMIT = ("mutation($n: String!, $s: Int!, $t: String) { submitReview(confirmationCode: $n, stars: $s, text: $t) {"
          + REVIEW_FIELDS + "} }")
HIDE = "mutation($id: ID!) { hideReview(reviewId: $id) { id public } }"
GUEST_VIEW = ("query($n: String!) { reservation(confirmationCode: $n) { myReview {" + REVIEW_FIELDS + "} reviews {" + REVIEW_FIELDS
              + "} customerRating } }")
HOST_VIEW = "{ hostReservations { confirmationCode customerRating myReview { id } reviews { id authorRole } } }"
RATING = "query($v: ID!) { vehicle(id: $v) { id rating reviewCount reviews {" + REVIEW_FIELDS + "} } }"
PAGE = "query($v: ID!, $f: Int, $a: ID) { vehicle(id: $v) { reviews(first: $f, after: $a) { id } } }"
SEARCH_RATINGS = "{ vehicles { id rating reviewCount } }"
EARNINGS = ("{ hostEarnings { reservation { confirmationCode } returnedAt baseCents platformFeeCents earningCents } }")
PAYMENTS = "query($n: String!) { reservation(confirmationCode: $n) { payments { kind } } }"

CAR = {"make": "Honda", "model": "Civic", "year": 2022, "vehicleClass": "COMPACT", "seats": 5, "transmission": "AUTOMATIC",
       "dailyRateCents": 4003, "city": "Plano", "state": "TX", "address": "1200 Main St, Apt 4"}


def z(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def fee(base: int) -> int:
    """Card D2: 20 %, rounded half up; the earning is what is left (Plan section 2)."""
    return (base * 20 + 50) // 100


class Person:
    def __init__(self, gw, name: str):
        account = new_customer()
        self.id, self.gql = account["user"]["id"], gw.as_user(account["token"])
        self.gql(PROFILE, {"i": {"fullName": name, "phone": "+1 214 555 0100"}})

    def __call__(self, query: str, variables: dict | None = None) -> dict:
        return self.gql(query, variables)

    def error_code(self, query: str, variables: dict | None = None) -> str | None:
        return self.gql.error_code(query, variables)


@pytest.fixture
def host(anon_gw) -> Person:
    return Person(anon_gw, "Morgan Lee Park")


@pytest.fixture
def guest(anon_gw) -> Person:
    return Person(anon_gw, "Riley Stone")


@pytest.fixture
def listed(anon_gw):
    made = []

    def make(owner: Person, **changes) -> str:
        vehicle_id = owner(LIST, {"i": {**CAR, **changes}})["listMyVehicle"]["id"]
        made.append((owner, vehicle_id))
        return vehicle_id

    yield make
    for owner, vehicle_id in made:
        owner(RETIRE, {"v": vehicle_id})


@pytest.fixture
def office(anon_gw, admin):
    return anon_gw.as_user(admin["token"])


def booked(guest: Person, vehicle_id: str, days: int = 1) -> str:
    soon = datetime.now(timezone.utc).replace(microsecond=0) + 3 * HOUR
    return guest(CREATE, {"v": vehicle_id, "p": z(soon), "r": z(soon + days * DAY)})["createReservation"]["confirmationCode"]


def trip(host: Person, guest: Person, vehicle_id: str, days: int = 1) -> str:
    """A COMPLETED reservation of `guest` on `host`'s vehicle, returned just now (P9: the host hands over and takes back)."""
    n = booked(guest, vehicle_id, days)
    assert host(PICK_UP, {"n": n})["pickUp"]["status"] == "ACTIVE"
    assert host(RETURN, {"n": n})["returnVehicle"]["status"] == "COMPLETED"
    return n


# --- F1 writing a review (F8.6) ------------------------------------------------------------------------------------

def test_only_a_completed_trip_can_be_reviewed(anon_gw, host, guest, listed):
    v = listed(host)
    n = booked(guest, v)
    assert guest.error_code(SUBMIT, {"n": n, "s": 5}) == "CANNOT_REVIEW"
    assert host.error_code(SUBMIT, {"n": n, "s": 5}) == "CANNOT_REVIEW"
    host(PICK_UP, {"n": n})
    assert guest.error_code(SUBMIT, {"n": n, "s": 5}) == "CANNOT_REVIEW", "ACTIVE is not COMPLETED"
    host(RETURN, {"n": n})
    r = guest(SUBMIT, {"n": n, "s": 5, "t": "  Clean car, easy pick-up.  "})["submitReview"]
    assert (r["authorRole"], r["stars"], r["text"], r["public"]) == ("CUSTOMER", 5, "Clean car, easy pick-up.", False)
    assert r["author"] == {"id": guest.id, "displayName": "Riley"}
    cancelled = booked(guest, v)
    guest(CANCEL, {"n": cancelled})
    assert guest.error_code(SUBMIT, {"n": cancelled, "s": 4}) == "CANNOT_REVIEW"
    assert anon_gw.error_code(SUBMIT, {"n": n, "s": 4}) == "UNAUTHENTICATED"


def test_somebody_else_sees_no_reservation(anon_gw, host, guest, listed):
    n = trip(host, guest, listed(host))
    assert Person(anon_gw, "Sam Doe").error_code(SUBMIT, {"n": n, "s": 1}) == "RESERVATION_NOT_FOUND"
    assert guest.error_code(SUBMIT, {"n": "SQ-NOPE00", "s": 1}) == "RESERVATION_NOT_FOUND"


@pytest.mark.parametrize("stars, text", [(0, None), (6, None), (-1, None), (5, "x" * 1001), (5, "bad\u0007bell")])
def test_a_review_that_breaks_its_rules(host, guest, listed, stars, text):
    n = trip(host, guest, listed(host))
    assert guest.error_code(SUBMIT, {"n": n, "s": stars, "t": text}) == "INVALID_REVIEW"
    assert guest(GUEST_VIEW, {"n": n})["reservation"]["myReview"] is None, "nothing is saved"


def test_a_lone_surrogate_is_refused(host, guest, listed):
    """Sent as ASCII bytes (card P10-L2): httpx cannot encode a lone surrogate itself."""
    n = trip(host, guest, listed(host))
    body = json.dumps({"query": SUBMIT, "variables": {"n": n, "s": 5, "t": "\ud800"}}).encode("ascii")
    answer = httpx.post(f"{guest.gql.base}/graphql", content=body, timeout=10,
                        headers={"Authorization": f"Bearer {guest.gql.token}", "Content-Type": "application/json"}).json()
    assert answer["errors"][0]["extensions"]["code"] == "INVALID_REVIEW"
    assert guest(GUEST_VIEW, {"n": n})["reservation"]["myReview"] is None, "nothing is saved"


def test_text_is_counted_in_code_points_and_may_be_left_out(host, guest, listed):
    v = listed(host)
    long_text = "🚗" * 1000
    assert guest(SUBMIT, {"n": trip(host, guest, v), "s": 4, "t": f"  {long_text}  "})["submitReview"]["text"] == long_text
    assert guest(SUBMIT, {"n": trip(host, guest, v), "s": 3, "t": "   "})["submitReview"]["text"] is None
    assert guest(SUBMIT, {"n": trip(host, guest, v), "s": 3})["submitReview"]["text"] is None


def test_once_per_side_and_of_two_at_once_one_wins(host, guest, listed):
    n = trip(host, guest, listed(host))
    with ThreadPoolExecutor(2) as pool:
        bodies = list(pool.map(lambda s: guest.gql.raw(SUBMIT, {"n": n, "s": s}), (2, 5)))
    saved = [b for b in bodies if not b.get("errors")]
    assert len(saved) == 1, bodies
    assert [b["errors"][0]["extensions"]["code"] for b in bodies if b.get("errors")] == ["ALREADY_REVIEWED"]
    assert guest.error_code(SUBMIT, {"n": n, "s": 1}) == "ALREADY_REVIEWED", "a review cannot be changed (card D4)"
    assert guest(GUEST_VIEW, {"n": n})["reservation"]["myReview"]["stars"] == saved[0]["data"]["submitReview"]["stars"]
    assert host(SUBMIT, {"n": n, "s": 4})["submitReview"]["authorRole"] == "HOST", "the other side still may"


# --- double blind (card D1) and the 14 days (card D5) ----------------------------------------------------------------

def test_a_review_is_public_only_once_both_sides_wrote(anon_gw, host, guest, listed):
    v = listed(host)
    n = trip(host, guest, v)
    guest(SUBMIT, {"n": n, "s": 2, "t": "Smelled of smoke."})
    seen = anon_gw(RATING, {"v": v})["vehicle"]
    assert (seen["rating"], seen["reviewCount"], seen["reviews"]) == (None, 0, []), "nothing leaks before it is public"
    assert [r for r in host(HOST_VIEW)["hostReservations"] if r["confirmationCode"] == n][0]["reviews"] == []
    assert guest(GUEST_VIEW, {"n": n})["reservation"]["myReview"]["public"] is False
    host(SUBMIT, {"n": n, "s": 5, "t": "Great guest."})
    seen = anon_gw(RATING, {"v": v})["vehicle"]
    assert (seen["rating"], seen["reviewCount"]) == (2.0, 1)
    assert [(r["stars"], r["text"], r["author"]["displayName"], r["public"]) for r in seen["reviews"]] == [(2, "Smelled of smoke.", "Riley", True)]
    both = guest(GUEST_VIEW, {"n": n})["reservation"]["reviews"]
    assert sorted(r["authorRole"] for r in both) == ["CUSTOMER", "HOST"]


def test_after_14_days_a_lone_review_is_public_and_no_more_can_be_written(anon_gw, host, guest, listed):
    v = listed(host)
    n = trip(host, guest, v)
    guest(SUBMIT, {"n": n, "s": 4})
    set_time(n, "returned_at", 14 * DAY - timedelta(minutes=1))
    assert anon_gw(RATING, {"v": v})["vehicle"]["reviewCount"] == 0, "not yet 14 days"
    set_time(n, "returned_at", 14 * DAY + timedelta(minutes=1))
    assert anon_gw(RATING, {"v": v})["vehicle"]["reviewCount"] == 1
    assert host.error_code(SUBMIT, {"n": n, "s": 1}) == "CANNOT_REVIEW", "the other side could read it first (card D5)"


def test_the_average_counts_public_reviews_only_with_one_decimal(anon_gw, host, guest, listed):
    v = listed(host)
    for stars in (5, 4, 4):
        n = trip(host, guest, v)
        guest(SUBMIT, {"n": n, "s": stars})
        host(SUBMIT, {"n": n, "s": 5})
    guest(SUBMIT, {"n": trip(host, guest, v), "s": 1})  # waits for the host: not counted
    seen = anon_gw(RATING, {"v": v})["vehicle"]
    assert (seen["rating"], seen["reviewCount"]) == (4.3, 3)


# --- F2 ratings on the vehicle --------------------------------------------------------------------------------------

def test_a_vehicle_without_reviews_is_new_not_zero(anon_gw, host, listed):
    v = listed(host)
    assert anon_gw(RATING, {"v": v})["vehicle"] == {"id": v, "rating": None, "reviewCount": 0, "reviews": []}
    rows = {r["id"]: r for r in anon_gw(SEARCH_RATINGS)["vehicles"]}
    assert (rows[v]["rating"], rows[v]["reviewCount"]) == (None, 0)


def test_reviews_come_newest_first_in_pages(anon_gw, host, guest, listed):
    v = listed(host)
    ids = []
    for _ in range(3):
        n = trip(host, guest, v)
        ids.append(guest(SUBMIT, {"n": n, "s": 5})["submitReview"]["id"])
        host(SUBMIT, {"n": n, "s": 5})
    newest = ids[::-1]
    assert [r["id"] for r in anon_gw(PAGE, {"v": v})["vehicle"]["reviews"]] == newest
    first = anon_gw(PAGE, {"v": v, "f": 2})["vehicle"]["reviews"]
    assert [r["id"] for r in first] == newest[:2]
    assert [r["id"] for r in anon_gw(PAGE, {"v": v, "f": 2, "a": first[-1]["id"]})["vehicle"]["reviews"]] == newest[2:]
    for bad in (0, 51):
        assert anon_gw.error_code(PAGE, {"v": v, "f": bad}) == "BAD_USER_INPUT"


def test_a_company_vehicle_review_is_public_at_once(anon_gw, guest, staff):
    """No host side (Plan F1): the customer's review needs nobody else."""
    counter = anon_gw.as_user(staff["token"])
    for c in anon_gw("{ vehicles(ownerType: COMPANY) { id } }")["vehicles"]:
        before = anon_gw(RATING, {"v": c["id"]})["vehicle"]["reviewCount"]
        soon = datetime.now(timezone.utc).replace(microsecond=0) + 3 * HOUR
        body = guest.gql.raw(CREATE, {"v": c["id"], "p": z(soon), "r": z(soon + DAY)})
        if body.get("errors"):
            continue
        n = body["data"]["createReservation"]["confirmationCode"]
        counter(PICK_UP, {"n": n})
        counter(RETURN, {"n": n})
        assert guest(SUBMIT, {"n": n, "s": 3})["submitReview"]["public"] is True
        assert anon_gw(RATING, {"v": c["id"]})["vehicle"]["reviewCount"] == before + 1
        return
    raise AssertionError("no company vehicle was free")


def test_an_admin_hides_a_review_and_it_counts_no_more(anon_gw, host, guest, listed, office):
    v = listed(host)
    n = trip(host, guest, v)
    review = guest(SUBMIT, {"n": n, "s": 1, "t": "spam"})["submitReview"]
    host(SUBMIT, {"n": n, "s": 5})
    assert anon_gw(RATING, {"v": v})["vehicle"]["reviewCount"] == 1
    for somebody in (guest, host):
        assert somebody.error_code(HIDE, {"id": review["id"]}) == "FORBIDDEN"
    assert anon_gw.error_code(HIDE, {"id": review["id"]}) == "UNAUTHENTICATED"
    assert office(HIDE, {"id": review["id"]})["hideReview"]["public"] is False
    assert office(HIDE, {"id": review["id"]})["hideReview"]["public"] is False, "again: nothing changes"
    assert office.error_code(HIDE, {"id": "999999999"}) == "REVIEW_NOT_FOUND"
    seen = anon_gw(RATING, {"v": v})["vehicle"]
    assert (seen["rating"], seen["reviewCount"], seen["reviews"]) == (None, 0, [])


# --- F3 the guest's rating --------------------------------------------------------------------------------------------

def test_only_the_host_who_got_the_request_sees_the_guest_rating(anon_gw, host, guest, listed):
    v = listed(host)
    n = trip(host, guest, v)
    guest(SUBMIT, {"n": n, "s": 5})
    host(SUBMIT, {"n": n, "s": 3})
    other_host = Person(anon_gw, "Jordan Fox")
    later = booked(guest, listed(other_host, instantBook=False), days=2)
    row = [r for r in other_host(HOST_VIEW)["hostReservations"] if r["confirmationCode"] == later][0]
    assert row["customerRating"] == 3.0
    assert guest(GUEST_VIEW, {"n": later})["reservation"]["customerRating"] is None, "not for the customer"
    assert [r for r in host(HOST_VIEW)["hostReservations"] if r["confirmationCode"] == n][0]["customerRating"] == 3.0
    fresh = Person(anon_gw, "Casey Ng")
    newer = booked(fresh, v, days=2)
    assert [r for r in host(HOST_VIEW)["hostReservations"] if r["confirmationCode"] == newer][0]["customerRating"] is None


# --- F4 host earnings (F8.5, cards D2, D3) -----------------------------------------------------------------------------

def test_the_host_earns_the_rent_less_the_fee(anon_gw, host, guest, listed):
    v = listed(host)
    n = booked(guest, v, days=2)
    host(PICK_UP, {"n": n})
    back = host(RETURN, {"n": n})["returnVehicle"]
    rows = host(EARNINGS)["hostEarnings"]
    assert [r["reservation"]["confirmationCode"] for r in rows] == [n]
    base = back["subtotalCents"] + (back["lateFeeCents"] or 0)
    assert base == 2 * 4003, "tax is no income (card D3)"
    assert (rows[0]["baseCents"], rows[0]["platformFeeCents"], rows[0]["earningCents"]) == (base, fee(base), base - fee(base))
    assert rows[0]["platformFeeCents"] == 1601 and rows[0]["earningCents"] == 6405, "round the fee half up, subtract for the earning"
    assert {p["kind"] for p in guest(PAYMENTS, {"n": n})["reservation"]["payments"]} <= {"AUTHORIZED", "CAPTURED", "CHARGED", "VOIDED"}
    assert guest(EARNINGS)["hostEarnings"] == [] and Person(anon_gw, "Sam Doe")(EARNINGS)["hostEarnings"] == []
    assert anon_gw.error_code(EARNINGS) == "UNAUTHENTICATED"


def test_a_late_fee_is_shared_by_the_same_rule(host, guest, listed):
    v = listed(host)
    n = booked(guest, v)
    host(PICK_UP, {"n": n})
    set_time(n, "pickup_at", DAY + 5 * HOUR)
    set_time(n, "return_at", 5 * HOUR)
    back = host(RETURN, {"n": n})["returnVehicle"]
    assert back["lateFeeCents"] and back["lateFeeCents"] > 0
    row = host(EARNINGS)["hostEarnings"][0]
    base = back["subtotalCents"] + back["lateFeeCents"]
    assert (row["baseCents"], row["platformFeeCents"], row["earningCents"]) == (base, fee(base), base - fee(base))


def test_reservations_that_never_ran_earn_nothing(anon_gw, host, guest, listed):
    v = listed(host)
    cancelled = booked(guest, v)
    guest(CANCEL, {"n": cancelled})
    request = booked(guest, listed(host, instantBook=False))
    host("mutation($n: String!) { declineReservation(confirmationCode: $n) { status } }", {"n": request})
    assert host(EARNINGS)["hostEarnings"] == []
    n = trip(host, guest, v)
    assert [r["reservation"]["confirmationCode"] for r in host(EARNINGS)["hostEarnings"]] == [n]


def test_company_returns_are_nobody_s_earnings(anon_gw, guest, staff, office):
    counter = anon_gw.as_user(staff["token"])
    assert counter(EARNINGS)["hostEarnings"] == [] and office(EARNINGS)["hostEarnings"] == []
