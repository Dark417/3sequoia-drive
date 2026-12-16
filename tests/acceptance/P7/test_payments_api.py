"""P7 exit criteria, payments (Requirements F7.2; rules in docs/Tasks.md section 10; contracts/graphql/booking.graphqls).
Through graphql-gateway. What happens while payment-service is down is checked by the probe of the phase exit (P7-F7-T1).
"""
import random
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from conftest import new_customer, set_time

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
START = datetime(2040, 3, 4, 10, tzinfo=timezone.utc)
PAID = " id confirmationCode status totalCents lateFeeCents finalTotalCents paymentPending payments { kind amountCents at } "
CREATE = ("mutation($v: ID!, $p: DateTime!, $r: DateTime!, $m: PaymentMethod, $o: [OptionInput!]) { createReservation(vehicleId: $v, pickupAt: $p, "
          "returnAt: $r, paymentMethod: $m, options: $o) {" + PAID + "} }")
CREATE_CLASS = ("mutation($l: ID!, $p: DateTime!, $r: DateTime!, $m: PaymentMethod) { createClassReservation(locationId: $l, vehicleClass: MIDSIZE, "
                "pickupAt: $p, returnAt: $r, paymentMethod: $m) {" + PAID + "} }")
CHANGE = "mutation($n: String!, $p: DateTime!, $r: DateTime!) { changeReservationDates(confirmationCode: $n, pickupAt: $p, returnAt: $r) {" + PAID + "} }"
MINE = "query($n: String!) { reservation(confirmationCode: $n) {" + PAID + "} }"
AT_THE_COUNTER = "query($n: String!) { staffReservations(confirmationCode: $n) {" + PAID + "} }"
CANCEL = "mutation($n: String!) { cancelReservation(confirmationCode: $n) { status } }"
PICK_UP = "mutation($n: String!) { pickUp(confirmationCode: $n, odometer: 100, fuel: 8) { status } }"
RETURN = "mutation($n: String!) { returnVehicle(confirmationCode: $n, odometer: 200, fuel: 8) {" + PAID + "} }"
ADD_LOCATION = "mutation($i: LocationInput!) { addLocation(input: $i) { id } }"
ADD_VEHICLE = "mutation($i: VehicleInput!) { addVehicle(input: $i) { id } }"
SEARCH = "query($p: DateTime, $r: DateTime) { vehicles(pickupAt: $p, returnAt: $r) { id } }"


def z(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def days(first: int, last: int) -> dict:
    return {"p": z(START + first * DAY), "r": z(START + last * DAY)}


@pytest.fixture
def counter(anon_gw, staff):
    return anon_gw.as_user(staff["token"])


@pytest.fixture
def me(anon_gw):
    return anon_gw.as_user(new_customer()["token"])


@pytest.fixture
def branch(anon_gw, admin) -> str:
    code = "".join(random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(8))
    return anon_gw.as_user(admin["token"])(ADD_LOCATION, {"i": {"code": code, "name": "Test Branch", "city": "Waco", "state": "TX"}})["addLocation"]["id"]


@pytest.fixture
def new_vehicle(anon_gw, admin, branch):
    def add() -> str:
        return anon_gw.as_user(admin["token"])(ADD_VEHICLE, {"i": {
            "make": "Toyota", "model": "Camry", "year": 2025, "vehicleClass": "MIDSIZE", "seats": 5, "transmission": "AUTOMATIC",
            "dailyRateCents": 5000, "locationId": branch}})["addVehicle"]["id"]
    return add


@pytest.fixture
def vehicle(new_vehicle) -> str:
    return new_vehicle()


def is_free(gql, vehicle_id: str, window: dict) -> bool:
    return vehicle_id in {v["id"] for v in gql(SEARCH, window)["vehicles"]}


def steps(r: dict) -> list[tuple[str, int]]:
    return [(p["kind"], p["amountCents"]) for p in r["payments"]]


def settled(gql, code: str) -> dict:
    """The reservation once nothing is pending; booking may finish a payment after its answer, at the latest with the next round."""
    for _ in range(100):
        r = gql(MINE, {"n": code})["reservation"]
        if not r["paymentPending"]:
            return r
        time.sleep(1)
    raise AssertionError(f"still pending: {r}")


def test_booking_authorizes_and_the_return_captures(counter, me, vehicle):
    before = datetime.now(timezone.utc).replace(microsecond=0)
    r = me(CREATE, {"v": vehicle, **days(0, 2), "m": "TEST_APPROVED", "o": [{"code": "INSURANCE", "quantity": 1}]})["createReservation"]
    n, total = r["confirmationCode"], r["totalCents"]
    assert total == 13000 + 1073
    assert steps(r) == [("AUTHORIZED", total)] and r["paymentPending"] is False
    assert z(before) <= r["payments"][0]["at"] <= z(datetime.now(timezone.utc))
    assert me(MINE, {"n": n})["reservation"] == r == counter(AT_THE_COUNTER, {"n": n})["staffReservations"][0]
    counter(PICK_UP, {"n": n})
    assert steps(settled(me, n)) == [("AUTHORIZED", total)], "the pick-up takes nothing"
    counter(RETURN, {"n": n})
    done = settled(me, n)
    assert steps(done) == [("AUTHORIZED", total), ("CAPTURED", total)] and done["finalTotalCents"] == total
    assert done["payments"][0] == r["payments"][0]
    assert counter.error_code(RETURN, {"n": n}) == "INVALID_TRANSITION"
    assert steps(settled(me, n)) == steps(done)


def test_without_a_card_the_approved_one_is_used(me, vehicle, branch):
    assert [k for k, _ in steps(me(CREATE, {"v": vehicle, **days(0, 1)})["createReservation"])] == ["AUTHORIZED"]
    r = me(CREATE_CLASS, {"l": branch, **days(1, 2), "m": None})["createClassReservation"]
    assert steps(r) == [("AUTHORIZED", r["totalCents"])]


def test_the_late_fee_is_charged_on_top(counter, me, vehicle):
    """Card D5 = A: the authorization is captured in full, the rest is a row of its own."""
    r = me(CREATE, {"v": vehicle, **days(0, 2)})["createReservation"]
    n = r["confirmationCode"]
    counter(PICK_UP, {"n": n})
    set_time(n, "return_at", 3 * HOUR - timedelta(minutes=5))
    counter(RETURN, {"n": n})
    done = settled(me, n)
    assert done["lateFeeCents"] == 2500 and done["finalTotalCents"] == r["totalCents"] + 2500
    assert steps(done) == [("AUTHORIZED", r["totalCents"]), ("CAPTURED", r["totalCents"]), ("CHARGED", 2500)]


def test_a_cancel_gives_the_authorization_back(me, vehicle):
    r = me(CREATE, {"v": vehicle, **days(0, 2)})["createReservation"]
    me(CANCEL, {"n": r["confirmationCode"]})
    assert steps(settled(me, r["confirmationCode"])) == [("AUTHORIZED", r["totalCents"]), ("VOIDED", r["totalCents"])]


def test_a_no_show_gives_the_authorization_back(counter, me, vehicle):
    r = me(CREATE, {"v": vehicle, **days(0, 2)})["createReservation"]
    set_time(r["confirmationCode"], "pickup_at", 25 * HOUR)
    counter("mutation { markNoShows }")  # the job of every minute may have been faster
    done = settled(me, r["confirmationCode"])
    assert done["status"] == "NO_SHOW"
    assert steps(done) == [("AUTHORIZED", r["totalCents"]), ("VOIDED", r["totalCents"])]


@pytest.mark.parametrize("card, code", [("TEST_DECLINED", "PAYMENT_DECLINED"), ("TEST_TIMEOUT", "PAYMENT_TIMEOUT")])
def test_a_card_that_fails_books_and_holds_nothing(me, vehicle, branch, card, code):
    """The client's own limit is 10 s (conftest.Gql), like the gateway's: the answer must come before that."""
    assert me.error_code(CREATE, {"v": vehicle, **days(0, 2), "m": card}) == code
    assert is_free(me, vehicle, days(0, 2))
    assert me.error_code(CREATE_CLASS, {"l": branch, **days(0, 2), "m": card}) == code
    assert is_free(me, vehicle, days(0, 2)) and me("{ reservations { id } }")["reservations"] == []
    r = me(CREATE, {"v": vehicle, **days(0, 2), "m": "TEST_APPROVED"})["createReservation"]
    assert steps(r) == [("AUTHORIZED", r["totalCents"])]


def test_a_taken_vehicle_is_said_before_the_card(me, vehicle):
    me(CREATE, {"v": vehicle, **days(0, 2)})
    assert me.error_code(CREATE, {"v": vehicle, **days(1, 3), "m": "TEST_DECLINED"}) == "VEHICLE_UNAVAILABLE"


def test_new_dates_authorize_the_new_total_first(counter, me, vehicle):
    r = me(CREATE, {"v": vehicle, **days(0, 2)})["createReservation"]
    n, old = r["confirmationCode"], r["totalCents"]
    new = me(CHANGE, {"n": n, **days(1, 6)})["changeReservationDates"]["totalCents"]
    assert new > old
    assert steps(settled(me, n)) == [("AUTHORIZED", old), ("AUTHORIZED", new), ("VOIDED", old)]
    counter(PICK_UP, {"n": n})
    counter(RETURN, {"n": n})
    assert steps(settled(me, n)) == [("AUTHORIZED", old), ("AUTHORIZED", new), ("VOIDED", old), ("CAPTURED", new)]


def test_a_change_that_fails_keeps_the_authorization(me, vehicle):
    r = me(CREATE, {"v": vehicle, **days(0, 2)})["createReservation"]
    me(CREATE, {"v": vehicle, **days(5, 6)})
    assert me.error_code(CHANGE, {"n": r["confirmationCode"], **days(4, 7)}) == "VEHICLE_UNAVAILABLE"
    now = settled(me, r["confirmationCode"])
    assert now["totalCents"] == r["totalCents"] and open_cents(now) == r["totalCents"]


def open_cents(r: dict) -> int:
    """Authorized and neither captured nor given back."""
    return sum({"AUTHORIZED": 1, "CHARGED": 0}.get(kind, -1) * cents for kind, cents in steps(r))


def test_whatever_wins_the_ledger_fits_the_reservation(counter, me, new_vehicle):
    """Two changes, a cancel and a pick-up at the same moment: live = its total is authorized, once; cancelled = nothing is."""
    for _ in range(8):
        r = me(CREATE, {"v": new_vehicle(), **days(0, 2)})["createReservation"]
        n = r["confirmationCode"]
        calls = [lambda: me.raw(CHANGE, {"n": n, **days(1, 4)}), lambda: me.raw(CHANGE, {"n": n, **days(1, 4)}), lambda: me.raw(CANCEL, {"n": n}),
                 lambda: counter.raw(PICK_UP, {"n": n})]
        random.shuffle(calls)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda call: call(), calls))
        now = settled(me, n)
        for _ in range(50):  # a change that lost gives its own authorization back after its answer
            if open_cents(now) == (0 if now["status"] == "CANCELLED" else now["totalCents"]):
                break
            time.sleep(0.2)
            now = settled(me, n)
        if now["status"] == "CANCELLED":
            assert open_cents(now) == 0, now
            continue
        assert open_cents(now) == now["totalCents"], now
        if now["status"] == "CONFIRMED":
            me(CANCEL, {"n": n})
            assert open_cents(settled(me, n)) == 0
        else:
            counter(RETURN, {"n": n})
            done = settled(me, n)
            assert open_cents(done) == 0
            assert sum(c for k, c in steps(done) if k in ("CAPTURED", "CHARGED")) == done["finalTotalCents"]


def test_two_returns_at_the_same_time_take_the_money_once(counter, me, vehicle):
    r = me(CREATE, {"v": vehicle, **days(0, 2)})["createReservation"]
    n = r["confirmationCode"]
    counter(PICK_UP, {"n": n})
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: counter.raw(RETURN, {"n": n}), range(8)))
    assert sum(not a.get("errors") for a in answers) == 1, answers
    assert steps(settled(me, n)) == [("AUTHORIZED", r["totalCents"]), ("CAPTURED", r["totalCents"])]
