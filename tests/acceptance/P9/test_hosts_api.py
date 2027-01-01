"""P9 exit criteria, host vehicles (Requirements F8.1 to F8.4; docs/proposals/P9 Plan.md, every card = its recommended option;
contracts/graphql/fleet.graphqls, booking.graphqls, user.graphqls). Through graphql-gateway, as several accounts.

Every vehicle a test lists is retired when the test ends (Plan section 8): the locked tests of P0 to P7 count on the catalogue
having company vehicles at the public locations only.
"""
import random
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from conftest import new_customer, set_time

HOUR, DAY = timedelta(hours=1), timedelta(days=1)

VEHICLE = (" id make model year vehicleClass seats transmission dailyRateCents ownerType instantBook retiredAt blockedDates"
           " owner { id displayName } location { id code name city state airportFeeCents } ")
LIST = "mutation($i: HostVehicleInput!) { listMyVehicle(input: $i) {" + VEHICLE + "} }"
UPDATE = "mutation($v: ID!, $i: HostVehicleInput!) { updateMyVehicle(id: $v, input: $i) {" + VEHICLE + "} }"
RETIRE = "mutation($v: ID!) { retireMyVehicle(id: $v) { id retiredAt } }"
BLOCK = "mutation($v: ID!, $d: [String!]!) { blockDates(vehicleId: $v, dates: $d) { id blockedDates } }"
UNBLOCK = "mutation($v: ID!, $d: [String!]!) { unblockDates(vehicleId: $v, dates: $d) { id blockedDates } }"
MINE = "{ myVehicles { id retiredAt } }"
ONE = "query($v: ID!) { vehicle(id: $v) {" + VEHICLE + "} }"
SEARCH = "query($p: DateTime, $r: DateTime, $o: OwnerType) { vehicles(pickupAt: $p, returnAt: $r, ownerType: $o) { id ownerType } }"
LOCATIONS = "{ locations { id code } }"
PROFILE = "mutation($i: ProfileInput!) { updateProfile(input: $i) { id displayName } }"

RES = (" id confirmationCode status totalCents expiresAt cancelledByHost pickupAddress paymentPending payments { kind amountCents }"
       " host { id displayName } customer { id displayName } lineItems { kind amountCents } ")
CREATE = ("mutation($v: ID!, $p: DateTime!, $r: DateTime!, $o: [OptionInput!], $d: ID) { createReservation(vehicleId: $v, pickupAt: $p, "
          "returnAt: $r, options: $o, dropoffLocationId: $d) {" + RES + "} }")
QUOTE = "query($v: ID!, $p: DateTime!, $r: DateTime!, $o: [OptionInput!]) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r, options: $o) { totalCents } }"
GUEST_VIEW = "query($n: String!) { reservation(confirmationCode: $n) {" + RES + "} }"
HOST_VIEW = "{ hostReservations {" + RES + "} }"
ACCEPT = "mutation($n: String!) { acceptReservation(confirmationCode: $n) { status expiresAt pickupAddress } }"
DECLINE = "mutation($n: String!) { declineReservation(confirmationCode: $n) { status pickupAddress } }"
HOST_CANCEL = "mutation($n: String!) { hostCancelReservation(confirmationCode: $n) { status cancelledByHost } }"
CANCEL = "mutation($n: String!) { cancelReservation(confirmationCode: $n) { status } }"
PICK_UP = "mutation($n: String!) { pickUp(confirmationCode: $n, odometer: 100, fuel: 8) { status } }"
RETURN = "mutation($n: String!) { returnVehicle(confirmationCode: $n, odometer: 250, fuel: 7) { status finalTotalCents pickupAddress } }"
CLASS_OFFERS = "query($l: ID!, $p: DateTime!, $r: DateTime!) { classOffers(locationId: $l, pickupAt: $p, returnAt: $r) { vehicleClass example { id } } }"
SET_RATE = "mutation($l: ID!) { setClassRate(locationId: $l, vehicleClass: MIDSIZE, dailyRateCents: 999) { dailyRateCents } }"

ADDRESS = "1200 Main St, Apt 4"
CAR = {"make": "Honda", "model": "Civic", "year": 2022, "vehicleClass": "COMPACT", "seats": 5, "transmission": "AUTOMATIC",
       "dailyRateCents": 4000, "city": "Plano", "state": "TX", "address": ADDRESS}
START = datetime(2041, 5, 6, 10, tzinfo=timezone.utc)
MIDNIGHT = START.replace(hour=0)


def z(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def at(first: float, last: float, start: datetime = START) -> dict:
    return {"p": z(start + first * DAY), "r": z(start + last * DAY)}


def day(t: datetime) -> str:
    return t.strftime("%Y-%m-%d")


def found(gql, vehicle_id: str, window: dict, owner_type: str | None = None) -> bool:
    return vehicle_id in {v["id"] for v in gql(SEARCH, {**window, "o": owner_type})["vehicles"]}


def steps(r: dict) -> list[tuple[str, int]]:
    return [(p["kind"], p["amountCents"]) for p in r["payments"]]


def eventually(check, what: str, seconds: float = 75):
    """The answer of `check()` once it is truthy. booking's jobs run every minute."""
    until = time.monotonic() + seconds
    while True:
        got = check()
        if got or time.monotonic() > until:
            assert got, what
            return got
        time.sleep(1)


def settled(guest, n: str) -> dict:
    """The reservation once no payment is pending; booking may finish one after its answer, at the latest with the next round."""
    def look():
        r = guest(GUEST_VIEW, {"n": n})["reservation"]
        return None if r["paymentPending"] else r
    return eventually(look, f"{n}: a payment still pending")


class Person:
    """A fresh account through the gateway; with a profile (a phone number) unless `profile` is False."""

    def __init__(self, gw, profile: bool = True, name: str = "Avery Quinn"):
        account = new_customer()
        self.id, self.email, self.gql = account["user"]["id"], account["user"]["email"], gw.as_user(account["token"])
        if profile:
            self.gql(PROFILE, {"i": {"fullName": name, "phone": "+1 214 555 0100"}})

    def __call__(self, query: str, variables: dict | None = None) -> dict:
        return self.gql(query, variables)

    def error_code(self, query: str, variables: dict | None = None) -> str | None:
        return self.gql.error_code(query, variables)


@pytest.fixture
def listed(anon_gw):
    """`listed(host, **changes)` lists a vehicle for `host`; every one is retired when the test ends."""
    made = []

    def make(host: Person, **changes) -> dict:
        v = host(LIST, {"i": {**CAR, **changes}})["listMyVehicle"]
        made.append((host, v["id"]))
        return v

    yield make
    for host, vehicle_id in made:
        host(RETIRE, {"v": vehicle_id})


@pytest.fixture
def host(anon_gw) -> Person:
    return Person(anon_gw, name="Morgan Lee Park")


@pytest.fixture
def guest(anon_gw) -> Person:
    return Person(anon_gw, name="Riley Stone")


@pytest.fixture
def counter(anon_gw, staff):
    return anon_gw.as_user(staff["token"])


@pytest.fixture
def office(anon_gw, admin):
    return anon_gw.as_user(admin["token"])


# --- F8.1 listing ---------------------------------------------------------------------------------------------------

def test_a_listed_vehicle_can_be_found_and_booked_at_once(anon_gw, host, guest, listed):
    v = listed(host)
    assert {k: v[k] for k in CAR if k in v} == {k: CAR[k] for k in CAR if k in v}
    assert (v["ownerType"], v["instantBook"], v["retiredAt"], v["blockedDates"]) == ("HOST", True, None, [])
    assert v["owner"] == {"id": host.id, "displayName": "Morgan"}
    loc = v["location"]
    assert (loc["code"], loc["name"], loc["city"], loc["state"], loc["airportFeeCents"]) == (f"H-{loc['id']}", "Plano", "Plano", "TX", 0)
    assert ADDRESS not in str(anon_gw(ONE, {"v": v["id"]})), "the address is never on the vehicle or its location (card D1)"
    assert loc["id"] not in {l["id"] for l in anon_gw(LOCATIONS)["locations"]}
    window = at(0, 2)
    assert found(anon_gw, v["id"], window) and found(anon_gw, v["id"], window, "HOST")
    assert not found(anon_gw, v["id"], window, "COMPANY")
    r = guest(CREATE, {"v": v["id"], **window})["createReservation"]
    assert r["status"] == "CONFIRMED" and r["expiresAt"] is None and r["totalCents"] == 2 * 4000 + 660
    assert r["host"] == {"id": host.id, "displayName": "Morgan"}
    assert [i["kind"] for i in r["lineItems"]] == ["RENTAL", "TAX"]


def test_the_rules_of_an_admin_vehicle_apply(host):
    for bad in ({"year": 1989}, {"seats": 0}, {"dailyRateCents": 99}, {"make": " "}, {"model": "x" * 51}, {"city": ""}, {"state": "Tx"},
                {"address": "a" * 201}, {"address": "  "}):
        assert host.error_code(LIST, {"i": {**CAR, **bad}}) == "INVALID_VEHICLE", bad
    assert host(MINE)["myVehicles"] == []


def test_a_host_needs_a_profile_and_somebody_signed_in(anon_gw):
    assert Person(anon_gw, profile=False).error_code(LIST, {"i": CAR}) == "PROFILE_INCOMPLETE"
    assert anon_gw.error_code(LIST, {"i": CAR}) == "UNAUTHENTICATED"
    assert anon_gw.error_code(MINE) == "UNAUTHENTICATED"


def test_only_the_host_changes_a_vehicle(anon_gw, host, listed, office):
    v = listed(host)
    other = Person(anon_gw)
    company = anon_gw("{ vehicles(ownerType: COMPANY) { id } }")["vehicles"][0]["id"]
    for vehicle_id in (v["id"], company, "999999"):
        assert other.error_code(UPDATE, {"v": vehicle_id, "i": CAR}) == "VEHICLE_NOT_FOUND"
        assert other.error_code(RETIRE, {"v": vehicle_id}) == "VEHICLE_NOT_FOUND"
        assert other.error_code(BLOCK, {"v": vehicle_id, "d": [day(START)]}) == "VEHICLE_NOT_FOUND"
        assert other.error_code(UNBLOCK, {"v": vehicle_id, "d": [day(START)]}) == "VEHICLE_NOT_FOUND"
    assert office.error_code(UPDATE, {"v": v["id"], "i": CAR}) == "VEHICLE_NOT_FOUND", "an Admin is no host either"
    assert other(MINE)["myVehicles"] == [] and other(ONE, {"v": v["id"]})["vehicle"]["blockedDates"] is None
    assert host(ONE, {"v": v["id"]})["vehicle"]["make"] == "Honda", "nothing changed"


def test_updating_and_retiring(anon_gw, host, guest, listed):
    v = listed(host)
    changed = host(UPDATE, {"v": v["id"], "i": {**CAR, "model": "Accord", "dailyRateCents": 4500, "instantBook": False}})["updateMyVehicle"]
    assert (changed["model"], changed["dailyRateCents"], changed["instantBook"]) == ("Accord", 4500, False)
    assert changed["location"]["id"] == v["location"]["id"], "the same place stays the same location"
    host(UPDATE, {"v": v["id"], "i": {**CAR, "instantBook": True}})
    r = guest(CREATE, {"v": v["id"], **at(10, 12)})["createReservation"]
    assert host.error_code(UPDATE, {"v": v["id"], "i": {**CAR, "city": "Frisco"}}) == "VEHICLE_HAS_BOOKINGS"
    assert host.error_code(UPDATE, {"v": v["id"], "i": {**CAR, "address": "1 Elm St"}}) == "VEHICLE_HAS_BOOKINGS"
    assert host.error_code(UPDATE, {"v": v["id"], "i": {**CAR, "vehicleClass": "SUV"}}) == "VEHICLE_HAS_BOOKINGS"
    assert host(UPDATE, {"v": v["id"], "i": {**CAR, "dailyRateCents": 9000}})["updateMyVehicle"]["dailyRateCents"] == 9000
    assert guest(GUEST_VIEW, {"n": r["confirmationCode"]})["reservation"]["totalCents"] == r["totalCents"], "reservations keep their price"
    retired = host(RETIRE, {"v": v["id"]})["retireMyVehicle"]
    assert retired["retiredAt"] and host(RETIRE, {"v": v["id"]})["retireMyVehicle"]["retiredAt"] == retired["retiredAt"]
    assert not found(anon_gw, v["id"], at(20, 21))
    assert guest.error_code(CREATE, {"v": v["id"], **at(20, 21)}) == "VEHICLE_UNAVAILABLE"
    assert guest(GUEST_VIEW, {"n": r["confirmationCode"]})["reservation"]["status"] == "CONFIRMED"
    assert host(MINE)["myVehicles"] == [{"id": v["id"], "retiredAt": retired["retiredAt"]}]
    assert guest(CANCEL, {"n": r["confirmationCode"]})["cancelReservation"]["status"] == "CANCELLED"


def test_an_admin_may_take_a_host_vehicle_down(anon_gw, host, listed, office):
    v = listed(host)
    office("mutation($v: ID!) { retireVehicle(id: $v) { id } }", {"v": v["id"]})
    assert not found(anon_gw, v["id"], at(0, 1))


# --- F8.2 calendar ----------------------------------------------------------------------------------------------------

def test_blocked_days_cannot_be_booked(anon_gw, host, guest, listed):
    v = listed(host)
    first, second = MIDNIGHT + 30 * DAY, MIDNIGHT + 31 * DAY
    blocked = host(BLOCK, {"v": v["id"], "d": [day(second), day(first), day(first)]})["blockDates"]["blockedDates"]
    assert blocked == [day(first), day(second)]
    assert host(BLOCK, {"v": v["id"], "d": [day(first)]})["blockDates"]["blockedDates"] == blocked, "blocked already stays blocked"
    assert not found(anon_gw, v["id"], {"p": z(first + 23 * HOUR), "r": z(first + 25 * HOUR)})
    assert found(anon_gw, v["id"], {"p": z(first - 2 * HOUR), "r": z(first)}), "a day is [00:00Z, next 00:00Z)"
    assert guest.error_code(CREATE, {"v": v["id"], "p": z(first - DAY), "r": z(first + HOUR)}) == "VEHICLE_UNAVAILABLE"
    left = host(UNBLOCK, {"v": v["id"], "d": [day(first), day(START + 90 * DAY)]})["unblockDates"]["blockedDates"]
    assert left == [day(second)]
    assert guest(CREATE, {"v": v["id"], "p": z(first), "r": z(first + DAY)})["createReservation"]["status"] == "CONFIRMED"


def test_a_booked_day_cannot_be_blocked(host, guest, listed):
    v = listed(host)
    guest(CREATE, {"v": v["id"], "p": z(MIDNIGHT + 40 * DAY + 20 * HOUR), "r": z(MIDNIGHT + 42 * DAY)})
    asked = [day(MIDNIGHT + d * DAY) for d in (39, 40, 41, 42, 43)]
    body = host.gql.raw(BLOCK, {"v": v["id"], "d": asked})
    assert body["errors"][0]["extensions"]["code"] == "DATES_BOOKED"
    assert body["errors"][0]["extensions"]["dates"] == [day(MIDNIGHT + 40 * DAY), day(MIDNIGHT + 41 * DAY)]
    assert host(ONE, {"v": v["id"]})["vehicle"]["blockedDates"] == [], "refused as a whole"


@pytest.mark.parametrize("dates", [[], ["2041-13-01"], ["2041-5-6"], ["2041-05-06T00:00:00Z"], ["2001-01-01"], [day(MIDNIGHT + d * DAY) for d in range(367)]])
def test_days_that_are_not_allowed(host, listed, dates):
    v = listed(host)
    assert host.error_code(BLOCK, {"v": v["id"], "d": dates}) == "INVALID_DATES"
    assert host.error_code(UNBLOCK, {"v": v["id"], "d": dates}) == "INVALID_DATES"


def test_a_block_and_a_booking_of_the_same_day_one_wins(host, anon_gw, listed):
    v = listed(host)
    guests = [Person(anon_gw) for _ in range(10)]
    for round_ in range(10):
        target = START + (100 + 3 * round_) * DAY
        with ThreadPoolExecutor(2) as pool:
            blocked = pool.submit(host.gql.raw, BLOCK, {"v": v["id"], "d": [day(target)]})
            booked = pool.submit(guests[round_].gql.raw, CREATE, {"v": v["id"], "p": z(target + 10 * HOUR), "r": z(target + 12 * HOUR)})
        won = [not f.result().get("errors") for f in (blocked, booked)]
        assert won.count(True) == 1, (round_, blocked.result(), booked.result())


# --- F8.3 one list ----------------------------------------------------------------------------------------------------

def test_the_list_mixes_both_and_booking_by_class_never_assigns_a_host_vehicle(anon_gw, host, guest, listed, office):
    v = listed(host, vehicleClass="MIDSIZE", dailyRateCents=3000)
    window = at(50, 52)
    both = anon_gw(SEARCH, {**window, "o": None})["vehicles"]
    assert {x["ownerType"] for x in both} == {"COMPANY", "HOST"}
    assert [x for x in both if x["ownerType"] == "COMPANY"] == anon_gw(SEARCH, {**window, "o": "COMPANY"})["vehicles"]
    assert {x["id"] for x in anon_gw(SEARCH, {**window, "o": "HOST"})["vehicles"]} >= {v["id"]}
    assert anon_gw(CLASS_OFFERS, {"l": v["location"]["id"], **window})["classOffers"] == [], "the host's place offers no class"
    for loc in anon_gw(LOCATIONS)["locations"]:
        for offer in anon_gw(CLASS_OFFERS, {"l": loc["id"], **window})["classOffers"]:
            assert offer["example"]["id"] != v["id"]


def test_class_rates_never_apply_to_a_host_vehicle(anon_gw, host, listed, office):
    v = listed(host, vehicleClass="MIDSIZE", dailyRateCents=3100)
    office(SET_RATE, {"l": v["location"]["id"]})
    assert anon_gw(ONE, {"v": v["id"]})["vehicle"]["dailyRateCents"] == 3100


def test_only_the_display_name_of_a_host_is_public(anon_gw, host, guest, listed):
    v = listed(host)
    owner = "query($v: ID!) { vehicle(id: $v) { owner { id displayName profile { fullName phone } } } }"
    for viewer in (anon_gw, guest.gql):
        assert viewer(owner, {"v": v["id"]})["vehicle"]["owner"] == {"id": host.id, "displayName": "Morgan", "profile": None}
        assert viewer.error_code("query($v: ID!) { vehicle(id: $v) { owner { email } } }", {"v": v["id"]}) == "FORBIDDEN"
    assert host(owner, {"v": v["id"]})["vehicle"]["owner"]["profile"]["phone"] == "+1 214 555 0100", "the host sees their own"


# --- F8.4 requests --------------------------------------------------------------------------------------------------

def test_a_request_holds_the_vehicle_until_the_host_accepts(anon_gw, host, guest, listed):
    v = listed(host, instantBook=False)
    before = datetime.now(timezone.utc).replace(microsecond=0)
    r = guest(CREATE, {"v": v["id"], **at(60, 62)})["createReservation"]
    n = r["confirmationCode"]
    assert r["status"] == "PENDING" and r["pickupAddress"] is None
    assert z(before + DAY) <= r["expiresAt"] <= z(datetime.now(timezone.utc) + DAY), "24 hours, the pick-up is far away (card D3)"
    assert steps(r) == [("AUTHORIZED", r["totalCents"])], "authorized at the request (card D4)"
    assert not found(anon_gw, v["id"], at(60, 62)) and guest.error_code(CREATE, {"v": v["id"], **at(61, 63)}) == "VEHICLE_UNAVAILABLE"
    assert [x["confirmationCode"] for x in host(HOST_VIEW)["hostReservations"]] == [n]
    seen = host(HOST_VIEW)["hostReservations"][0]
    assert seen["customer"] == {"id": guest.id, "displayName": "Riley"} and seen["pickupAddress"] is None
    assert host.error_code("{ hostReservations { customer { email } } }") == "FORBIDDEN", "the host sees the guest's display name only"
    accepted = host(ACCEPT, {"n": n})["acceptReservation"]
    assert accepted["status"] == "CONFIRMED" and accepted["pickupAddress"] == ADDRESS
    assert guest(GUEST_VIEW, {"n": n})["reservation"]["pickupAddress"] == ADDRESS
    assert host.error_code(ACCEPT, {"n": n}) == "CANNOT_ACCEPT" and host.error_code(DECLINE, {"n": n}) == "CANNOT_ACCEPT"


def test_a_short_request_expires_an_hour_before_the_pick_up(host, guest, listed):
    v = listed(host, instantBook=False)
    soon = (datetime.now(timezone.utc) + 3 * HOUR).replace(minute=0, second=0, microsecond=0) + HOUR
    r = guest(CREATE, {"v": v["id"], "p": z(soon), "r": z(soon + DAY)})["createReservation"]
    assert r["expiresAt"] == z(soon - HOUR)
    guest(CANCEL, {"n": r["confirmationCode"]})
    late = datetime.now(timezone.utc) + 90 * timedelta(minutes=1)
    assert guest.error_code(CREATE, {"v": v["id"], "p": z(late), "r": z(late + DAY)}) == "TOO_LATE_TO_REQUEST"
    host(UPDATE, {"v": v["id"], "i": {**CAR, "instantBook": True}})
    assert guest(CREATE, {"v": v["id"], "p": z(late), "r": z(late + DAY)})["createReservation"]["status"] == "CONFIRMED"


def test_a_declined_request_frees_the_vehicle_and_the_money(anon_gw, host, guest, listed):
    v = listed(host, instantBook=False)
    r = guest(CREATE, {"v": v["id"], **at(70, 71)})["createReservation"]
    assert host(DECLINE, {"n": r["confirmationCode"]})["declineReservation"] == {"status": "DECLINED", "pickupAddress": None}
    assert found(anon_gw, v["id"], at(70, 71))
    done = settled(guest, r["confirmationCode"])
    assert steps(done) == [("AUTHORIZED", r["totalCents"]), ("VOIDED", r["totalCents"])]
    assert guest.error_code(CANCEL, {"n": r["confirmationCode"]}) == "CANNOT_CANCEL"


def test_the_guest_may_withdraw_a_request(anon_gw, host, guest, listed):
    v = listed(host, instantBook=False)
    r = guest(CREATE, {"v": v["id"], **at(72, 73)})["createReservation"]
    assert guest(CANCEL, {"n": r["confirmationCode"]})["cancelReservation"]["status"] == "CANCELLED"
    assert found(anon_gw, v["id"], at(72, 73)) and host.error_code(ACCEPT, {"n": r["confirmationCode"]}) == "CANNOT_ACCEPT"


def test_a_request_nobody_answers_expires(anon_gw, host, guest, listed):
    v = listed(host, instantBook=False)
    r = guest(CREATE, {"v": v["id"], **at(74, 75)})["createReservation"]
    n = r["confirmationCode"]
    set_time(n, "expires_at", timedelta(minutes=1))
    assert host.error_code(ACCEPT, {"n": n}) == "CANNOT_ACCEPT", "the time decides, not the job (Plan section 2)"
    eventually(lambda: guest(GUEST_VIEW, {"n": n})["reservation"]["status"] == "EXPIRED", "the job of every minute marks it EXPIRED")
    eventually(lambda: found(anon_gw, v["id"], at(74, 75)), "the vehicle is free again")
    done = settled(guest, n)
    assert steps(done) == [("AUTHORIZED", r["totalCents"]), ("VOIDED", r["totalCents"])]


def test_an_accept_and_a_decline_at_once_one_wins(anon_gw, host, listed):
    """Plan section 3, F8.4: 50 times, exactly one of the two. Both need PENDING (card P9-D2 = A): a cancel may follow an accept."""
    v = listed(host, instantBook=False)
    guest = Person(anon_gw)
    for i in range(50):
        r = guest(CREATE, {"v": v["id"], **at(200 + 2 * i, 201 + 2 * i)})["createReservation"]
        n = r["confirmationCode"]
        with ThreadPoolExecutor(2) as pool:
            accept = pool.submit(host.gql.raw, ACCEPT, {"n": n})
            decline = pool.submit(host.gql.raw, DECLINE, {"n": n})
        won = [not f.result().get("errors") for f in (accept, decline)]
        assert won.count(True) == 1, (i, accept.result(), decline.result())
        status = guest(GUEST_VIEW, {"n": n})["reservation"]["status"]
        assert status == ("CONFIRMED" if won[0] else "DECLINED")
        if won[0]:
            guest(CANCEL, {"n": n})


def test_nobody_books_their_own_vehicle(host, listed):
    v = listed(host)
    assert host.error_code(CREATE, {"v": v["id"], **at(80, 81)}) == "OWN_VEHICLE"
    assert host.error_code(QUOTE, {"v": v["id"], **at(80, 81)}) == "OWN_VEHICLE"


def test_host_vehicles_have_no_options_and_no_one_way(anon_gw, host, guest, listed):
    """Card D8."""
    v = listed(host)
    branch = anon_gw(LOCATIONS)["locations"][0]["id"]
    insurance = [{"code": "INSURANCE", "quantity": 1}]
    assert guest.error_code(CREATE, {"v": v["id"], **at(82, 83), "o": insurance}) == "NOT_FOR_HOST_VEHICLES"
    assert guest.error_code(QUOTE, {"v": v["id"], **at(82, 83), "o": insurance}) == "NOT_FOR_HOST_VEHICLES"
    assert guest.error_code(CREATE, {"v": v["id"], **at(82, 83), "d": branch}) == "NOT_FOR_HOST_VEHICLES"
    r = guest(CREATE, {"v": v["id"], **at(82, 83), "d": v["location"]["id"]})["createReservation"]
    assert [i["kind"] for i in r["lineItems"]] == ["RENTAL", "TAX"]


def test_only_the_host_answers_and_sees_requests(anon_gw, host, guest, listed, counter):
    v = listed(host, instantBook=False)
    r = guest(CREATE, {"v": v["id"], **at(84, 85)})["createReservation"]
    n = r["confirmationCode"]
    for somebody in (guest, Person(anon_gw), counter):
        for op in (ACCEPT, DECLINE, HOST_CANCEL):
            assert somebody.error_code(op, {"n": n}) == "RESERVATION_NOT_FOUND"
    assert anon_gw.error_code(ACCEPT, {"n": n}) == "UNAUTHENTICATED" and anon_gw.error_code(HOST_VIEW) == "UNAUTHENTICATED"
    assert n not in {x["confirmationCode"] for x in guest(HOST_VIEW)["hostReservations"]}
    assert guest(GUEST_VIEW, {"n": n})["reservation"]["status"] == "PENDING"


def test_a_host_may_cancel_a_confirmed_reservation(anon_gw, host, guest, listed):
    """Card D7."""
    v = listed(host)
    r = guest(CREATE, {"v": v["id"], **at(86, 87)})["createReservation"]
    n = r["confirmationCode"]
    assert host(HOST_CANCEL, {"n": n})["hostCancelReservation"] == {"status": "CANCELLED", "cancelledByHost": True}
    assert found(anon_gw, v["id"], at(86, 87))
    done = settled(guest, n)
    assert done["cancelledByHost"] is True and steps(done) == [("AUTHORIZED", r["totalCents"]), ("VOIDED", r["totalCents"])]
    assert host.error_code(HOST_CANCEL, {"n": n}) == "CANNOT_CANCEL"
    mine = guest(CREATE, {"v": v["id"], **at(88, 89)})["createReservation"]["confirmationCode"]
    guest(CANCEL, {"n": mine})
    assert guest(GUEST_VIEW, {"n": mine})["reservation"]["cancelledByHost"] is False


# --- hand-over (card D5) ------------------------------------------------------------------------------------------------

def test_the_host_hands_over_and_takes_back(anon_gw, host, guest, listed, counter, office):
    v = listed(host)
    soon = datetime.now(timezone.utc).replace(microsecond=0) + 3 * HOUR
    r = guest(CREATE, {"v": v["id"], "p": z(soon), "r": z(soon + DAY)})["createReservation"]
    n = r["confirmationCode"]
    for somebody in (counter, office, guest, Person(anon_gw)):
        assert somebody.error_code(PICK_UP, {"n": n}) == "FORBIDDEN"
    assert host(PICK_UP, {"n": n})["pickUp"]["status"] == "ACTIVE"
    assert counter.error_code(RETURN, {"n": n}) == "FORBIDDEN"
    back = host(RETURN, {"n": n})["returnVehicle"]
    assert back["status"] == "COMPLETED" and back["finalTotalCents"] == r["totalCents"] and back["pickupAddress"] == ADDRESS


def test_a_host_cannot_work_the_counter(anon_gw, host, guest, listed):
    """A host's rights are about their own vehicles only: a company reservation is still FORBIDDEN."""
    listed(host)
    company = anon_gw("{ vehicles(ownerType: COMPANY) { id } }")["vehicles"]
    start = START + DAY * random.randrange(300, 3000)
    for c in company:
        body = guest.gql.raw(CREATE, {"v": c["id"], "p": z(start), "r": z(start + DAY)})
        if not body.get("errors"):
            n = body["data"]["createReservation"]["confirmationCode"]
            assert host.error_code(PICK_UP, {"n": n}) == "FORBIDDEN"
            guest(CANCEL, {"n": n})
            return
    raise AssertionError("no company vehicle was free")


def test_company_vehicles_have_no_host(guest):
    company = guest("{ vehicles(ownerType: COMPANY) { id ownerType instantBook owner { id } } }")["vehicles"]
    assert company and all(c["ownerType"] == "COMPANY" and c["instantBook"] is True and c["owner"] is None for c in company)
