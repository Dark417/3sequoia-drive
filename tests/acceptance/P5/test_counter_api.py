"""P5 exit criteria (Requirements F3.4, F3.5, F5.1 to F5.5; rules in docs/Tasks.md 7.1 and 7.2; contracts/graphql).

Business calls go through graphql-gateway, as ui-web does. Every test makes its own customer and books its own random
far-future window. Times in the past are set in the database (`conftest.set_time`); everything else is black box.
"""
import base64
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from conftest import new_customer, set_time

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
PROFILE = "fullName phone licenseNumber licenseExpiresOn"
UPDATE = "mutation($i: ProfileInput!) { updateProfile(input: $i) { id email profile { " + PROFILE + " } } }"
ME = "{ me { id profile { " + PROFILE + " } } }"
FIELDS = """ id confirmationCode status pickupAt returnAt dailyRateCents totalCents pickedUpAt returnedAt
  odometerOut odometerIn fuelOut fuelIn lateFeeCents finalTotalCents vehicle { id } customer { id } """
CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) {" + FIELDS + "} }"
CANCEL = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { status } }"
ONE = "query($c: String!) { reservation(confirmationCode: $c) {" + FIELDS + "} }"
FIND = "query($c: String, $e: String) { staffReservations(confirmationCode: $c, email: $e) {" + FIELDS + "} }"
PICK_UP = "mutation($c: String!, $o: Int!, $f: Int!) { pickUp(confirmationCode: $c, odometer: $o, fuel: $f) {" + FIELDS + "} }"
RETURN = "mutation($c: String!, $o: Int!, $f: Int!) { returnVehicle(confirmationCode: $c, odometer: $o, fuel: $f) {" + FIELDS + "} }"
NO_SHOWS = "mutation { markNoShows }"
AVAILABLE = "query($p: DateTime, $r: DateTime) { vehicles(pickupAt: $p, returnAt: $r) { id } }"
JANE = {"fullName": "Jane Roe", "phone": "+1 214 555 0100", "licenseNumber": "TX-1234567", "licenseExpiresOn": "2090-06-30"}


def z(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def parsed(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def window(days: int = 3) -> dict:
    start = datetime(2035, 1, 1, tzinfo=timezone.utc) + random.randrange(50 * 365 * 24) * HOUR
    return {"p": z(start), "r": z(start + days * DAY)}


@pytest.fixture(scope="module")
def vehicle_ids(gw) -> list[str]:
    return [v["id"] for v in gw("{ vehicles { id } }")["vehicles"]]


@pytest.fixture
def me(anon_gw, staff):
    """A fresh customer's connection to the supergraph, with `.account` ({"token", "user"}). Afterwards Staff take back what is
    still out: a vehicle that is not returned cannot be handed over again (VEHICLE_NOT_RETURNED, P6)."""
    account = new_customer()
    gql = anon_gw.as_user(account["token"])
    gql.account = account
    yield gql
    for r in gql("{ reservations { confirmationCode status } }")["reservations"]:
        if r["status"] == "ACTIVE":
            anon_gw.as_user(staff["token"])(RETURN, at(r["confirmationCode"], 2_000_000_000))


@pytest.fixture
def counter(anon_gw, staff):
    return anon_gw.as_user(staff["token"])


@pytest.fixture
def booked(me, vehicle_ids) -> dict:
    return me(CREATE, {"v": random.choice(vehicle_ids), **window()})["createReservation"]


def at(code: str, odometer: int = 12000, fuel: int = 8) -> dict:
    return {"c": code, "o": odometer, "f": fuel}


def claims(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


# --- F3.4: profile -------------------------------------------------------------------------

def test_profile_is_null_until_saved_then_kept(me):
    account = me.account["user"]
    assert me(ME)["me"] == {"id": account["id"], "profile": None}
    saved = me(UPDATE, {"i": {**JANE, "fullName": "  Jane Roe "}})["updateProfile"]
    assert saved == {"id": account["id"], "email": account["email"], "profile": JANE}
    assert me(ME)["me"]["profile"] == JANE
    short = {"fullName": "Jane R", "phone": "5550100"}  # replaces everything: what is left out is cleared
    assert me(UPDATE, {"i": short})["updateProfile"]["profile"] == {**short, "licenseNumber": None, "licenseExpiresOn": None}


@pytest.mark.parametrize("change", [
    {"fullName": ""}, {"fullName": "   "}, {"fullName": "x" * 101}, {"fullName": "a\nb"},
    {"phone": ""}, {"phone": "5" * 33}, {"licenseNumber": ""}, {"licenseNumber": "9" * 33},
    {"licenseExpiresOn": ""}, {"licenseExpiresOn": "2031-02-29"}, {"licenseExpiresOn": "2031-2-01"},
    {"licenseExpiresOn": "20310201"}, {"licenseExpiresOn": "1899-12-31"}, {"licenseExpiresOn": "2031-02-01T00:00:00Z"},
], ids=lambda c: "-".join(f"{k}:{v[:12]!r}" for k, v in c.items()))
def test_an_invalid_profile_saves_nothing(me, change):
    me(UPDATE, {"i": JANE})
    assert me.error_code(UPDATE, {"i": {**JANE, **change}}) == "INVALID_PROFILE"
    assert me(ME)["me"]["profile"] == JANE


def test_profile_limits_are_inclusive(me):
    edge = {"fullName": "é" * 100, "phone": "5" * 32, "licenseNumber": "9" * 32, "licenseExpiresOn": "1900-01-01"}
    assert me(UPDATE, {"i": edge})["updateProfile"]["profile"] == edge


def test_update_profile_needs_a_signed_in_user(anon_gw):
    assert anon_gw.error_code(UPDATE, {"i": JANE}) == "UNAUTHENTICATED"


def test_a_profile_is_visible_to_its_owner_and_staff_only(me, users, staff):
    me(UPDATE, {"i": JANE})
    entity = "query($r: [_Any!]!) { _entities(representations: $r) { ... on User { id profile { licenseNumber } } } }"
    ref = {"r": [{"__typename": "User", "id": me.account["user"]["id"]}]}
    seen = lambda token: users.as_user(token)(entity, ref)["_entities"][0]["profile"]  # noqa: E731
    assert seen(me.account["token"]) == {"licenseNumber": JANE["licenseNumber"]}
    assert seen(staff["token"]) == {"licenseNumber": JANE["licenseNumber"]}
    assert seen(new_customer()["token"]) is None and seen(None) is None


# --- F3.4: an expired licence blocks, a missing one does not (user, 2026-12-15: A) --------

def test_an_expired_licence_blocks_the_booking_and_holds_nothing(me, vehicle_ids):
    v, w = random.choice(vehicle_ids), window()
    day_before = (parsed(w["p"]) - DAY).strftime("%Y-%m-%d")
    me(UPDATE, {"i": {**JANE, "licenseExpiresOn": day_before}})
    assert me.error_code(CREATE, {"v": v, **w}) == "LICENSE_EXPIRED"
    assert v in {x["id"] for x in me(AVAILABLE, {"p": w["p"], "r": w["r"]})["vehicles"]}
    assert me("{ reservations { id } }")["reservations"] == []
    # local time rules come first, the vehicle comes after
    assert me.error_code(CREATE, {"v": v, "p": w["p"], "r": w["p"]}) == "INVALID_DATES"
    assert me.error_code(CREATE, {"v": "999999", **w}) == "LICENSE_EXPIRED"


def test_a_licence_valid_through_the_pickup_day_is_enough(me, vehicle_ids):
    w = window()
    me(UPDATE, {"i": {**JANE, "licenseExpiresOn": w["p"][:10]}})
    assert me(CREATE, {"v": random.choice(vehicle_ids), **w})["createReservation"]["status"] == "CONFIRMED"


def test_no_licence_on_file_can_book(me, vehicle_ids):
    book = lambda: me(CREATE, {"v": random.choice(vehicle_ids), **window()})["createReservation"]["status"]  # noqa: E731
    assert book() == "CONFIRMED"  # no profile at all
    me(UPDATE, {"i": {"fullName": "Jane Roe", "phone": "5550100"}})
    assert book() == "CONFIRMED"  # a profile without a licence


# --- F3.5: roles ---------------------------------------------------------------------------

def test_the_token_carries_the_role(me, staff):
    assert claims(me.account["token"])["role"] == "CUSTOMER"
    assert claims(staff["token"])["role"] == "STAFF"


def test_staff_operations_are_closed_to_customers_and_strangers(me, anon_gw, booked):
    code = booked["confirmationCode"]
    for who, expected in ((me, "FORBIDDEN"), (anon_gw, "UNAUTHENTICATED")):
        assert who.error_code(FIND, {"c": code}) == expected
        assert who.error_code(FIND, {}) == expected  # before any check of the arguments
        assert who.error_code(PICK_UP, at(code, -1)) == expected
        assert who.error_code(RETURN, at("SQ-NOPE00")) == expected
        assert who.error_code(NO_SHOWS) == expected
    assert me(ONE, {"c": code})["reservation"] == booked


# --- F5.1: find ----------------------------------------------------------------------------

def test_staff_find_by_code_or_by_email(me, counter, booked, vehicle_ids):
    other = me(CREATE, {"v": random.choice(vehicle_ids), **window()})["createReservation"]
    assert counter(FIND, {"c": booked["confirmationCode"]})["staffReservations"] == [booked]
    email = me.account["user"]["email"]
    found = counter(FIND, {"e": f"  {email.upper()} "})["staffReservations"]
    assert {r["id"] for r in found} == {booked["id"], other["id"]}
    assert found == me("{ reservations {" + FIELDS + "} }")["reservations"], "the same order as the customer sees"


def test_staff_see_the_customer_vehicle_and_branch(me, counter, booked):
    me(UPDATE, {"i": JANE})
    q = """query($c: String) { staffReservations(confirmationCode: $c) { status customer { email profile { fullName phone } }
      vehicle { make model location { code } } } }"""
    [r] = counter(q, {"c": booked["confirmationCode"]})["staffReservations"]
    assert r["customer"] == {"email": me.account["user"]["email"], "profile": {"fullName": "Jane Roe", "phone": JANE["phone"]}}
    assert r["vehicle"]["make"] and r["vehicle"]["location"]["code"]


def test_staff_search_edge_cases(counter, booked):
    for nothing in ({"c": "SQ-NOPE00"}, {"c": ""}, {"e": "nobody-at-all@example.com"}, {"e": "not an email"}, {"e": ""}):
        assert counter(FIND, nothing)["staffReservations"] == [], nothing
    assert counter.error_code(FIND, {}) == "BAD_USER_INPUT"
    assert counter.error_code(FIND, {"c": booked["confirmationCode"], "e": "a@example.com"}) == "BAD_USER_INPUT"


# --- F5.2, F5.3: pick up and return --------------------------------------------------------

def test_pick_up_and_return(me, counter, booked):
    code = booked["confirmationCode"]
    before = datetime.now(timezone.utc).replace(microsecond=0)
    out = counter(PICK_UP, at(code, 12000, 7))["pickUp"]
    assert before <= parsed(out["pickedUpAt"]) <= datetime.now(timezone.utc)
    assert out == {**booked, "status": "ACTIVE", "pickedUpAt": out["pickedUpAt"], "odometerOut": 12000, "fuelOut": 7}
    assert me(ONE, {"c": code})["reservation"] == out

    back = counter(RETURN, at(code, 12000, 0))["returnVehicle"]  # the same odometer is allowed
    assert parsed(back["returnedAt"]) >= parsed(out["pickedUpAt"])
    assert back == {**out, "status": "COMPLETED", "returnedAt": back["returnedAt"], "odometerIn": 12000, "fuelIn": 0,
                    "lateFeeCents": 0, "finalTotalCents": booked["totalCents"]}  # early: no refund, no fee
    assert me(ONE, {"c": code})["reservation"] == back


def test_every_other_status_change_is_refused(me, counter, vehicle_ids):
    def new(vehicle: str) -> str:
        return me(CREATE, {"v": vehicle, **window()})["createReservation"]["confirmationCode"]

    confirmed, active, completed, cancelled, no_show = (new(v) for v in random.sample(vehicle_ids, 5))
    counter(PICK_UP, at(active))
    counter(PICK_UP, at(completed))
    counter(RETURN, at(completed))
    me(CANCEL, {"c": cancelled})
    set_time(no_show, "pickup_at", 25 * HOUR)
    counter(NO_SHOWS)
    expected = {confirmed: "CONFIRMED", active: "ACTIVE", completed: "COMPLETED", cancelled: "CANCELLED", no_show: "NO_SHOW"}
    status = lambda: {r["confirmationCode"]: r["status"] for r in me("{ reservations { confirmationCode status } }")["reservations"]}  # noqa: E731
    assert status() == expected
    for code in (active, completed, cancelled, no_show):
        assert counter.error_code(PICK_UP, at(code)) == "INVALID_TRANSITION", expected[code]
    for code in (confirmed, completed, cancelled, no_show):
        assert counter.error_code(RETURN, at(code)) == "INVALID_TRANSITION", expected[code]
    for code in (active, completed, cancelled, no_show):
        assert me.error_code(CANCEL, {"c": code}) == "CANNOT_CANCEL", expected[code]
    assert status() == expected


def test_readings_are_checked(me, counter, booked):
    code = booked["confirmationCode"]
    for bad in (at(code, -1), at(code, 1, -1), at(code, 1, 9), at("SQ-NOPE00", -1)):
        assert counter.error_code(PICK_UP, bad) == "INVALID_READING", bad
    assert counter.error_code(PICK_UP, at("SQ-NOPE00")) == "RESERVATION_NOT_FOUND"
    assert me(ONE, {"c": code})["reservation"] == booked
    out = counter(PICK_UP, at(code, 0, 0))["pickUp"]  # zero is a reading
    assert (out["odometerOut"], out["fuelOut"]) == (0, 0)


def test_return_readings_are_checked(me, counter, booked):
    code = booked["confirmationCode"]
    out = counter(PICK_UP, at(code, 500))["pickUp"]
    for bad in (at(code, 499), at(code, -1), at(code, 600, -1), at(code, 600, 9)):
        assert counter.error_code(RETURN, bad) == "INVALID_READING", bad
    assert counter.error_code(RETURN, at("SQ-NOPE00")) == "RESERVATION_NOT_FOUND"
    assert me(ONE, {"c": code})["reservation"] == out


def test_concurrent_pick_ups_only_one_wins(me, counter, booked):
    calls = [at(booked["confirmationCode"], 1000 + i) for i in range(10)]
    with ThreadPoolExecutor(max_workers=10) as pool:
        answers = list(pool.map(lambda a: counter.raw(PICK_UP, a), calls))
    won = [a["data"]["pickUp"] for a in answers if not a.get("errors")]
    assert len(won) == 1, answers
    assert [a["errors"][0]["extensions"]["code"] for a in answers if a.get("errors")] == ["INVALID_TRANSITION"] * 9
    assert me(ONE, {"c": booked["confirmationCode"]})["reservation"] == won[0], "the winner's reading is the one kept"


# --- F5.4: late fee (card D1 = A). The exact borders are in the unit tests of both stacks. ---

def ceil_div(a: int, b: int) -> int:
    return -(-a // b)


@pytest.mark.parametrize("late, whole_days, hours", [
    (timedelta(minutes=28), 0, 0),
    (timedelta(minutes=90), 0, 2),
    (timedelta(hours=5, minutes=30), 0, 6),
    (timedelta(hours=26, minutes=30), 1, 3),
], ids=["grace", "two-started-hours", "six-hours-are-a-day", "a-day-and-three-hours"])
def test_late_fee(me, counter, booked, late, whole_days, hours):
    code, rate = booked["confirmationCode"], booked["dailyRateCents"]
    counter(PICK_UP, at(code))
    set_time(code, "return_at", late)
    back = counter(RETURN, at(code))["returnVehicle"]
    fee = whole_days * rate + min(rate, ceil_div(rate * hours, 6))
    assert (back["lateFeeCents"], back["finalTotalCents"]) == (fee, booked["totalCents"] + fee)
    assert back["totalCents"] == booked["totalCents"]


# --- F5.5: no-show (cards D4 = C, D5 = A) --------------------------------------------------

def is_free(gql, r: dict) -> bool:
    return r["vehicle"]["id"] in {v["id"] for v in gql(AVAILABLE, {"p": r["pickupAt"], "r": r["returnAt"]})["vehicles"]}


def test_a_no_show_frees_the_vehicle(me, counter, booked):
    assert not is_free(me, booked)
    set_time(booked["confirmationCode"], "pickup_at", 24 * HOUR + timedelta(minutes=1))
    assert counter(NO_SHOWS)["markNoShows"] >= 0  # the job that runs every minute may have marked it first
    assert me(ONE, {"c": booked["confirmationCode"]})["reservation"]["status"] == "NO_SHOW"
    deadline = time.monotonic() + 5  # when that job marked it, it may be releasing the vehicle right now
    while not is_free(me, booked):
        assert time.monotonic() < deadline, "NO_SHOW, but the vehicle is still held after 5 s"
        time.sleep(0.1)
    again = me(CREATE, {"v": booked["vehicle"]["id"], "p": booked["pickupAt"], "r": booked["returnAt"]})["createReservation"]
    assert again["status"] == "CONFIRMED"


def test_inside_the_grace_period_nothing_happens(me, counter, booked):
    code = booked["confirmationCode"]
    set_time(code, "pickup_at", 23 * HOUR + timedelta(minutes=50))
    counter(NO_SHOWS)
    assert me(ONE, {"c": code})["reservation"]["status"] == "CONFIRMED"
    assert not is_free(me, booked)
    assert counter(PICK_UP, at(code))["pickUp"]["status"] == "ACTIVE"


def test_the_job_marks_no_shows_without_anyone_asking(me, booked):
    set_time(booked["confirmationCode"], "pickup_at", 25 * HOUR)
    deadline = time.monotonic() + 80  # the job runs every minute
    while me(ONE, {"c": booked["confirmationCode"]})["reservation"]["status"] != "NO_SHOW":
        assert time.monotonic() < deadline, "still CONFIRMED after 80 s"
        time.sleep(2)
    for _ in range(10):  # the status is committed first, the vehicle is released right after
        if is_free(me, booked):
            return
        time.sleep(0.5)
    raise AssertionError("NO_SHOW, but the vehicle is still held")
