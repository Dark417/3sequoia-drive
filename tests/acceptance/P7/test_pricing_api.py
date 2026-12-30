"""P7 exit criteria, prices and one-way rentals (Requirements F2.5, F2.6, F7.1, F7.3; rules in docs/Tasks.md section 10;
contracts/graphql/booking.graphqls). Through graphql-gateway, as ui-web does. Every test has a location and vehicles of its own.
"""
import random
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from conftest import new_customer

DAY = timedelta(days=1)
START = datetime(2040, 3, 4, 10, tzinfo=timezone.utc)
OPTIONS = {"INSURANCE": (1500, 1), "CHILD_SEAT": (900, 3), "EXTRA_DRIVER": (1200, 3)}  # cents per day, most of them
ONE_WAY_FEE = 7500

MONEY = " days dailyRateCents subtotalCents taxCents totalCents lineItems { kind optionCode quantity amountCents } "
PLACES = " pickupLocation { id code } dropoffLocation { id code } "
RESERVATION = " id confirmationCode status pickupAt returnAt bookedClass vehicle { id } " + MONEY + PLACES
EXTRA = ", $o: [OptionInput!], $d: ID"
PASS = ", options: $o, dropoffLocationId: $d"
QUOTE = "query($v: ID!, $p: DateTime!, $r: DateTime!" + EXTRA + ") { quote(vehicleId: $v, pickupAt: $p, returnAt: $r" + PASS + ") {" + MONEY + PLACES + "} }"
QUOTE_CLASS = ("query($l: ID!, $c: VehicleClass!, $p: DateTime!, $r: DateTime!" + EXTRA + ") { quoteClass(locationId: $l, vehicleClass: $c, "
               "pickupAt: $p, returnAt: $r" + PASS + ") { vehicle { id }" + MONEY + PLACES + "} }")
QUOTE_CHANGE = "query($n: String!, $p: DateTime!, $r: DateTime!) { quoteChange(confirmationCode: $n, pickupAt: $p, returnAt: $r) {" + MONEY + PLACES + "} }"
CREATE = ("mutation($v: ID!, $p: DateTime!, $r: DateTime!" + EXTRA + ") { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r" + PASS
          + ") {" + RESERVATION + "} }")
CREATE_CLASS = ("mutation($l: ID!, $c: VehicleClass!, $p: DateTime!, $r: DateTime!" + EXTRA + ") { createClassReservation(locationId: $l, "
                "vehicleClass: $c, pickupAt: $p, returnAt: $r" + PASS + ") {" + RESERVATION + "} }")
CHANGE = "mutation($n: String!, $p: DateTime!, $r: DateTime!) { changeReservationDates(confirmationCode: $n, pickupAt: $p, returnAt: $r) {" + RESERVATION + "} }"
MINE = "query($n: String!) { reservation(confirmationCode: $n) {" + RESERVATION + "} }"
CANCEL = "mutation($n: String!) { cancelReservation(confirmationCode: $n) { status } }"
PICK_UP = "mutation($n: String!, $v: ID) { pickUp(confirmationCode: $n, odometer: 100, fuel: 8, vehicleId: $v) {" + RESERVATION + "} }"
RETURN = "mutation($n: String!) { returnVehicle(confirmationCode: $n, odometer: 200, fuel: 8) {" + RESERVATION + "} }"
PROFILE = "mutation($i: ProfileInput!) { updateProfile(input: $i) { id } }"

LOCATION = " id code name city state openingHours airportFeeCents "
ADD_LOCATION = "mutation($i: LocationInput!) { addLocation(input: $i) {" + LOCATION + "} }"
UPDATE_LOCATION = "mutation($id: ID!, $i: LocationInput!) { updateLocation(id: $id, input: $i) {" + LOCATION + "} }"
ADD_VEHICLE = "mutation($i: VehicleInput!) { addVehicle(input: $i) { id } }"
UPDATE_VEHICLE = "mutation($id: ID!, $i: VehicleInput!) { updateVehicle(id: $id, input: $i) { id } }"
WHERE = "query($id: ID!) { vehicle(id: $id) { location { id } } }"
SEARCH = "query($l: ID, $p: DateTime, $r: DateTime) { vehicles(locationId: $l, pickupAt: $p, returnAt: $r) { id } }"
ADD_MAINTENANCE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { addMaintenance(vehicleId: $v, startAt: $p, endAt: $r) { id } }"


def z(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def days(first: float, last: float) -> dict:
    """[START + first days, START + last days)."""
    return {"p": z(START + first * DAY), "r": z(START + last * DAY)}


def half_up(cents: int, basis_points: int) -> int:
    return (cents * basis_points + 5000) // 10000


def line(kind: str, cents: int, code: str | None = None, quantity: int = 1) -> dict:
    return {"kind": kind, "optionCode": code, "quantity": quantity, "amountCents": cents}


def price(rate: int, n: int, options: dict | None = None, one_way: bool = False, airport: int = 0) -> dict:
    """The contract's formula, written once more and independently of both stacks."""
    items = [line("RENTAL", rate * n)]
    if n >= 28:
        items.append(line("MONTHLY_DISCOUNT", -half_up(rate * n, 2000)))
    elif n >= 7:
        items.append(line("WEEKLY_DISCOUNT", -half_up(rate * n, 1000)))
    for code, (daily, _) in OPTIONS.items():
        if options and code in options:
            items.append(line("OPTION", n * daily * options[code], code, options[code]))
    if one_way:
        items.append(line("ONE_WAY_FEE", ONE_WAY_FEE))
    if airport:
        items.append(line("AIRPORT_FEE", airport))
    tax = half_up(sum(i["amountCents"] for i in items), 825)
    items.append(line("TAX", tax))
    return {"days": n, "dailyRateCents": rate, "subtotalCents": rate * n, "taxCents": tax,
            "totalCents": sum(i["amountCents"] for i in items), "lineItems": items}


def shown(r: dict) -> dict:
    return {k: r[k] for k in ("days", "dailyRateCents", "subtotalCents", "taxCents", "totalCents", "lineItems")}


def chosen(options: dict) -> list[dict]:
    return [{"code": c, "quantity": q} for c, q in options.items()]


@pytest.fixture
def boss(anon_gw, admin):
    return anon_gw.as_user(admin["token"])


@pytest.fixture
def counter(anon_gw, staff):
    return anon_gw.as_user(staff["token"])


@pytest.fixture
def me(anon_gw):
    return anon_gw.as_user(new_customer()["token"])


def location_input(**change) -> dict:
    code = "".join(random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(8))
    return {"code": code, "name": "Test Branch", "city": "Waco", "state": "TX", **change}


def place(boss, **change) -> str:
    return boss(ADD_LOCATION, {"i": location_input(**change)})["addLocation"]["id"]


@pytest.fixture
def here(boss) -> str:
    return place(boss)


@pytest.fixture
def there(boss) -> str:
    return place(boss)


def vehicle_input(location_id: str, **change) -> dict:
    return {"make": "Toyota", "model": "Camry", "year": 2025, "vehicleClass": "MIDSIZE", "seats": 5, "transmission": "AUTOMATIC",
            "dailyRateCents": 5000, "locationId": location_id, **change}


def add(boss, location_id: str, **change) -> str:
    return boss(ADD_VEHICLE, {"i": vehicle_input(location_id, **change)})["addVehicle"]["id"]


def is_free(gql, vehicle_id: str, window: dict) -> bool:
    return vehicle_id in {v["id"] for v in gql(SEARCH, window)["vehicles"]}


def found(gql, location_id: str, window: dict | None = None) -> list[str]:
    return [v["id"] for v in gql(SEARCH, {"l": location_id, **(window or {})})["vehicles"]]


def where(gql, vehicle_id: str) -> str:
    return gql(WHERE, {"id": vehicle_id})["vehicle"]["location"]["id"]


# --- F7.1: line items ----------------------------------------------------------------------

def test_without_extras_the_price_is_the_one_from_before(boss, me, anon_gw, here):
    v = add(boss, here)
    q = anon_gw(QUOTE, {"v": v, **days(0, 3)})["quote"]
    assert shown(q) == price(5000, 3)
    assert [i["kind"] for i in q["lineItems"]] == ["RENTAL", "TAX"]
    assert q["totalCents"] == 15000 + 1238
    assert q["pickupLocation"]["id"] == q["dropoffLocation"]["id"] == here
    assert anon_gw(QUOTE, {"v": v, **days(0, 3), "o": [], "d": here})["quote"] == q, "its own location is no one-way rental"
    r = me(CREATE, {"v": v, **days(0, 3)})["createReservation"]
    assert shown(r) == price(5000, 3)
    assert r["pickupLocation"] == r["dropoffLocation"] == q["pickupLocation"]


def test_everything_at_once_adds_up_to_the_cent(boss, me, anon_gw, there):
    airport = place(boss, airportFeeCents=1111)
    v = add(boss, airport, dailyRateCents=5333)
    extras = {"EXTRA_DRIVER": 2, "INSURANCE": 1, "CHILD_SEAT": 3}  # not in the order of the answer
    at = {"v": v, **days(0, 5), "o": chosen(extras), "d": there}
    expected = price(5333, 5, extras, one_way=True, airport=1111)
    q = anon_gw(QUOTE, at)["quote"]
    assert shown(q) == expected
    assert q["totalCents"] == sum(i["amountCents"] for i in q["lineItems"])
    assert (q["pickupLocation"]["id"], q["dropoffLocation"]["id"]) == (airport, there)
    r = me(CREATE, at)["createReservation"]
    assert shown(r) == expected
    assert (r["pickupLocation"], r["dropoffLocation"]) == (q["pickupLocation"], q["dropoffLocation"])
    assert me(MINE, {"n": r["confirmationCode"]})["reservation"] == r


def test_the_line_items_of_a_reservation_are_fixed(boss, me, here):
    i = location_input(airportFeeCents=2500)
    airport = boss(ADD_LOCATION, {"i": i})["addLocation"]["id"]
    v = add(boss, airport)
    r = me(CREATE, {"v": v, **days(0, 2), "o": chosen({"CHILD_SEAT": 1})})["createReservation"]
    assert shown(r) == price(5000, 2, {"CHILD_SEAT": 1}, airport=2500)
    boss(UPDATE_LOCATION, {"id": airport, "i": {**i, "airportFeeCents": 9900}})
    boss(UPDATE_VEHICLE, {"id": v, "i": vehicle_input(airport, dailyRateCents=8000)})
    assert me(MINE, {"n": r["confirmationCode"]})["reservation"] == r
    changed = me(CHANGE, {"n": r["confirmationCode"], **days(5, 8)})["changeReservationDates"]
    assert shown(changed) == price(5000, 3, {"CHILD_SEAT": 1}, airport=2500), "the rate and the airport fee of the booking stay"


def test_the_airport_fee_of_a_location(boss, anon_gw, here):
    i = location_input()
    new = boss(ADD_LOCATION, {"i": i})["addLocation"]
    assert new["airportFeeCents"] == 0
    for fee in (100_000, 1):
        assert boss(UPDATE_LOCATION, {"id": new["id"], "i": {**i, "airportFeeCents": fee}})["updateLocation"]["airportFeeCents"] == fee
    v = add(boss, new["id"])
    add(boss, here)
    assert shown(anon_gw(QUOTE, {"v": v, **days(0, 1)})["quote"]) == price(5000, 1, airport=1)
    assert shown(anon_gw(QUOTE_CLASS, {"l": new["id"], "c": "MIDSIZE", **days(0, 1)})["quoteClass"]) == price(5000, 1, airport=1)
    before = next(x for x in boss("{ locations {" + LOCATION + "} }")["locations"] if x["id"] == new["id"])
    for bad in (-1, 100_001):
        assert boss.error_code(ADD_LOCATION, {"i": location_input(airportFeeCents=bad)}) == "INVALID_LOCATION"
        assert boss.error_code(UPDATE_LOCATION, {"id": new["id"], "i": {**i, "airportFeeCents": bad}}) == "INVALID_LOCATION"
    assert before in boss("{ locations {" + LOCATION + "} }")["locations"]
    assert boss(UPDATE_LOCATION, {"id": new["id"], "i": i})["updateLocation"]["airportFeeCents"] == 0, "left out: none"


def test_the_fee_is_that_of_the_pick_up_location(boss, anon_gw, here):
    airport = place(boss, airportFeeCents=3000)
    assert shown(anon_gw(QUOTE, {"v": add(boss, here), **days(0, 1), "d": airport})["quote"]) == price(5000, 1, one_way=True)


EXPECT = ("mutation($v: ID!, $p: DateTime!, $r: DateTime!, $t: Int" + EXTRA + ") { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r, "
          "expectedTotalCents: $t" + PASS + ") {" + RESERVATION + "} }")
EXPECT_CLASS = ("mutation($l: ID!, $c: VehicleClass!, $p: DateTime!, $r: DateTime!, $t: Int" + EXTRA + ") { createClassReservation(locationId: $l, "
                "vehicleClass: $c, pickupAt: $p, returnAt: $r, expectedTotalCents: $t" + PASS + ") {" + RESERVATION + "} }")
EXPECT_CHANGE = ("mutation($n: String!, $p: DateTime!, $r: DateTime!, $t: Int) { changeReservationDates(confirmationCode: $n, pickupAt: $p, "
                 "returnAt: $r, expectedTotalCents: $t) {" + RESERVATION + "} }")


def new_total(gql, query: str, variables: dict) -> int:
    """What PRICE_CHANGED says the price is now."""
    error = gql.raw(query, variables)["errors"][0]
    assert error["extensions"]["code"] == "PRICE_CHANGED", error
    return error["extensions"]["totalCents"]


def test_another_price_than_the_customer_saw_books_nothing(boss, me, here):
    """Card P6-C1 = A (review PR #13, finding 3)."""
    v = add(boss, here)
    one, by_class = {"v": v, **days(0, 2)}, {"l": here, "c": "MIDSIZE", **days(0, 2)}
    seen = me(QUOTE, one)["quote"]["totalCents"]
    boss(UPDATE_VEHICLE, {"id": v, "i": vehicle_input(here, dailyRateCents=6000)})
    now = price(6000, 2)["totalCents"]
    for query, at in ((EXPECT, one), (EXPECT_CLASS, by_class)):
        assert new_total(me, query, {**at, "t": seen}) == now
        assert is_free(me, v, days(0, 2)), "nothing is held"
    assert me("{ reservations { id } }")["reservations"] == []
    r = me(EXPECT, {**one, "t": now})["createReservation"]
    assert shown(r) == price(6000, 2)
    assert me.error_code(EXPECT, {**one, "t": seen}) == "VEHICLE_UNAVAILABLE", "said before the price"
    n = {"n": r["confirmationCode"], **days(0, 3)}
    assert new_total(me, EXPECT_CHANGE, {**n, "t": now}) == price(6000, 3)["totalCents"]
    assert me(MINE, {"n": r["confirmationCode"]})["reservation"] == r
    assert shown(me(EXPECT_CHANGE, {**n, "t": price(6000, 3)["totalCents"]})["changeReservationDates"]) == price(6000, 3)
    assert me(EXPECT_CLASS, {**by_class, **days(3, 4), "t": price(6000, 1)["totalCents"]})["createClassReservation"]["status"] == "CONFIRMED"


# --- F7.3: discounts. Every other test here stays below 7 days. ------------------------------

@pytest.mark.parametrize("n, kind", [(6, None), (7, "WEEKLY_DISCOUNT"), (27, "WEEKLY_DISCOUNT"), (28, "MONTHLY_DISCOUNT"), (30, "MONTHLY_DISCOUNT")])
def test_discounts_begin_on_the_7th_and_28th_day(boss, me, here, n, kind):
    v = add(boss, here)
    for length in (n, n - 0.5):  # a started day counts
        q = me(QUOTE, {"v": v, **days(0, length)})["quote"]
        assert shown(q) == price(5000, n)
        assert [i["kind"] for i in q["lineItems"][1:-1]] == ([kind] if kind else [])
    assert shown(me(CREATE, {"v": v, **days(0, n)})["createReservation"]) == price(5000, n)


def test_a_discount_of_half_a_cent_is_rounded_up(boss, anon_gw, here):
    q = anon_gw(QUOTE, {"v": add(boss, here, dailyRateCents=5005), **days(0, 7)})["quote"]  # 10% of 35035 = 3503.5
    assert q["lineItems"][1]["amountCents"] == -3504
    assert shown(q) == price(5005, 7)


def test_options_and_fees_are_not_discounted(boss, anon_gw, there):
    airport = place(boss, airportFeeCents=1000)
    q = anon_gw(QUOTE, {"v": add(boss, airport), **days(0, 28), "o": chosen({"INSURANCE": 1}), "d": there})["quote"]
    assert [(i["kind"], i["amountCents"]) for i in q["lineItems"][:-1]] == [
        ("RENTAL", 140000), ("MONTHLY_DISCOUNT", -28000), ("OPTION", 42000), ("ONE_WAY_FEE", 7500), ("AIRPORT_FEE", 1000)]


def test_the_discount_comes_and_goes_with_the_dates(boss, me, here):
    r = me(CREATE, {"v": add(boss, here), **days(0, 3), "o": chosen({"CHILD_SEAT": 2})})["createReservation"]
    for window, n in ((days(0, 7), 7), (days(1, 29), 28), (days(2, 4), 2)):
        changed = me(CHANGE, {"n": r["confirmationCode"], **window})["changeReservationDates"]
        assert shown(changed) == price(5000, n, {"CHILD_SEAT": 2})


# --- F2.5: options -------------------------------------------------------------------------

def test_the_options_on_offer(anon_gw):
    offer = anon_gw("{ rentalOptions { code name dailyPriceCents maxQuantity } }")["rentalOptions"]
    assert [(o["code"], o["dailyPriceCents"], o["maxQuantity"]) for o in offer] == [(c, p, most) for c, (p, most) in OPTIONS.items()]
    assert [o["name"] for o in offer] == ["Insurance", "Child seat", "Extra driver"]


@pytest.mark.parametrize("bad", [
    [("GPS", 1)], [("", 1)], [("insurance", 1)], [("INSURANCE", 0)], [("INSURANCE", -1)], [("INSURANCE", 2)], [("CHILD_SEAT", 4)],
    [("CHILD_SEAT", 1), ("CHILD_SEAT", 1)], [("INSURANCE", 1), ("GPS", 1)],
], ids=str)
def test_an_option_that_is_not_possible_is_refused_everywhere(boss, me, here, bad):
    v = add(boss, here)
    o = [{"code": c, "quantity": q} for c, q in bad]
    one, by_class = {"v": v, **days(0, 2), "o": o}, {"l": here, "c": "MIDSIZE", **days(0, 2), "o": o}
    for query, variables in ((QUOTE, one), (CREATE, one), (QUOTE_CLASS, by_class), (CREATE_CLASS, by_class)):
        assert me.error_code(query, variables) == "INVALID_OPTION"
    assert me("{ reservations { id } }")["reservations"] == [] and is_free(me, v, days(0, 2))


def test_where_the_new_errors_come_in_the_order(boss, me, here):
    v = add(boss, here)
    bad = chosen({"GPS": 1})
    me(PROFILE, {"i": {"fullName": "Jane", "phone": "1", "licenseExpiresOn": "2030-01-01"}})
    assert me.error_code(CREATE, {"v": v, **days(0, 31), "o": bad}) == "RENTAL_TOO_LONG"
    assert me.error_code(CREATE, {"v": v, **days(0, 1), "o": bad}) == "INVALID_OPTION"
    assert me.error_code(CREATE, {"v": "999999999", **days(0, 1), "d": "999999999"}) == "LICENSE_EXPIRED"
    me(PROFILE, {"i": {"fullName": "Jane", "phone": "1"}})
    assert me.error_code(CREATE, {"v": "999999999", **days(0, 1), "d": "999999999"}) == "VEHICLE_NOT_FOUND"
    assert me.error_code(CREATE_CLASS, {"l": here, "c": "TRUCK", **days(0, 1), "d": "999999999"}) == "LOCATION_NOT_FOUND"
    assert me.error_code(CREATE_CLASS, {"l": here, "c": "TRUCK", **days(0, 1)}) == "CLASS_UNAVAILABLE"


def test_new_dates_count_the_options_again(boss, me, there):
    airport = place(boss, airportFeeCents=700)
    extras = {"INSURANCE": 1, "CHILD_SEAT": 2}
    r = me(CREATE, {"v": add(boss, airport), **days(0, 3), "o": chosen(extras), "d": there})["createReservation"]
    for window, n in ((days(0, 6), 6), (days(2, 4), 2)):
        expected = price(5000, n, extras, one_way=True, airport=700)
        q = me(QUOTE_CHANGE, {"n": r["confirmationCode"], **window})["quoteChange"]
        assert shown(q) == expected
        assert (q["pickupLocation"], q["dropoffLocation"]) == (r["pickupLocation"], r["dropoffLocation"])
        changed = me(CHANGE, {"n": r["confirmationCode"], **window})["changeReservationDates"]
        assert changed == {**r, "pickupAt": window["p"], "returnAt": window["r"], **expected}
        assert me(MINE, {"n": r["confirmationCode"]})["reservation"] == changed


# --- F2.6: one-way rentals -----------------------------------------------------------------

def test_after_a_one_way_rental_the_vehicle_belongs_to_the_other_location(boss, counter, me, here, there):
    v = add(boss, here)
    r = me(CREATE, {"v": v, **days(0, 3), "d": there})["createReservation"]
    assert shown(r) == price(5000, 3, one_way=True)
    assert (r["pickupLocation"]["id"], r["dropoffLocation"]["id"]) == (here, there)
    counter(PICK_UP, {"n": r["confirmationCode"]})
    assert where(me, v) == here and not is_free(me, v, days(10, 11))
    back = counter(RETURN, {"n": r["confirmationCode"]})["returnVehicle"]
    assert (back["status"], back["pickupLocation"], back["dropoffLocation"]) == ("COMPLETED", r["pickupLocation"], r["dropoffLocation"])
    assert where(me, v) == there
    assert found(me, there) == found(me, there, days(3, 5)) == [v] and found(me, here) == []
    nxt = me(CREATE, {"v": v, **days(3, 5)})["createReservation"]
    assert nxt["pickupLocation"]["id"] == nxt["dropoffLocation"]["id"] == there


def test_an_unknown_drop_off_location(boss, me, here):
    v = add(boss, here)
    for bad in ("999999999", "abc", "", "007"):
        one, by_class = {"v": v, **days(0, 1), "d": bad}, {"l": here, "c": "MIDSIZE", **days(0, 1), "d": bad}
        for query, variables in ((QUOTE, one), (CREATE, one), (QUOTE_CLASS, by_class), (CREATE_CLASS, by_class)):
            assert me.error_code(query, variables) == "LOCATION_NOT_FOUND", (bad, query)
    assert is_free(me, v, days(0, 1))


def test_no_one_way_rental_when_the_vehicle_is_needed_here_later(boss, me, here, there):
    """Card D4 = A."""
    v = add(boss, here)
    me(CREATE, {"v": v, **days(-3, -1)})  # earlier is no problem
    later = me(CREATE, {"v": v, **days(8, 9)})["createReservation"]
    assert me.error_code(CREATE, {"v": v, **days(0, 2), "d": there}) == "VEHICLE_UNAVAILABLE"
    assert is_free(me, v, days(0, 2)), "nothing is held"
    me(CANCEL, {"n": later["confirmationCode"]})
    boss(ADD_MAINTENANCE, {"v": v, **days(20, 21)})
    assert me.error_code(CREATE, {"v": v, **days(0, 2), "d": there}) == "VEHICLE_UNAVAILABLE"
    assert me(CREATE, {"v": v, **days(0, 2)})["createReservation"]["status"] == "CONFIRMED", "back here it can be rented"


def test_after_a_one_way_booking_nothing_later_until_it_is_cancelled(boss, me, here, there):
    v = add(boss, here)
    r = me(CREATE, {"v": v, **days(4, 6), "d": there})["createReservation"]
    for later in (days(6, 7), days(100, 101), days(3, 5)):
        assert not is_free(me, v, later)
        assert me.error_code(CREATE, {"v": v, **later}) == "VEHICLE_UNAVAILABLE"
        assert me.error_code(CREATE_CLASS, {"l": here, "c": "MIDSIZE", **later}) == "CLASS_UNAVAILABLE"
        assert boss.error_code(ADD_MAINTENANCE, {"v": v, **later}) == "MAINTENANCE_CONFLICT"
    assert me.error_code(CREATE, {"v": v, **days(50, 51), "d": there}) == "VEHICLE_UNAVAILABLE"
    assert me(CREATE, {"v": v, **days(2, 4)})["createReservation"]["status"] == "CONFIRMED", "before it: free"
    me(CANCEL, {"n": r["confirmationCode"]})
    assert is_free(me, v, days(4, 101)) and where(me, v) == here


def test_one_way_by_class_takes_a_vehicle_that_is_not_needed_later(boss, me, here, there):
    busy, spare = add(boss, here), add(boss, here)
    me(CREATE, {"v": busy, **days(8, 9)})
    at = {"l": here, "c": "MIDSIZE", **days(0, 2), "d": there}
    q = me(QUOTE_CLASS, at)["quoteClass"]
    assert (q["vehicle"]["id"], shown(q)) == (spare, price(5000, 2, one_way=True))
    assert (q["pickupLocation"]["id"], q["dropoffLocation"]["id"]) == (here, there)
    r = me(CREATE_CLASS, at)["createClassReservation"]
    assert (r["vehicle"]["id"], r["bookedClass"], shown(r)) == (spare, "MIDSIZE", price(5000, 2, one_way=True))
    for query in (QUOTE_CLASS, CREATE_CLASS):
        assert me.error_code(query, at) == "CLASS_UNAVAILABLE"
    assert me(CREATE_CLASS, {**at, "d": here})["createClassReservation"]["vehicle"]["id"] == busy


def test_a_swap_of_a_one_way_rental_follows_the_same_rule(boss, counter, me, here, there):
    first, busy, spare = (add(boss, here) for _ in range(3))
    r = me(CREATE_CLASS, {"l": here, "c": "MIDSIZE", **days(0, 2), "d": there})["createClassReservation"]
    assert r["vehicle"]["id"] == first
    me(CREATE, {"v": busy, **days(8, 9)})
    assert counter.error_code(PICK_UP, {"n": r["confirmationCode"], "v": busy}) == "VEHICLE_UNAVAILABLE"
    assert counter(PICK_UP, {"n": r["confirmationCode"], "v": spare})["pickUp"]["vehicle"]["id"] == spare
    assert is_free(me, first, days(0, 99)) and not is_free(me, spare, days(98, 99))
    counter(RETURN, {"n": r["confirmationCode"]})
    assert (where(me, first), where(me, spare)) == (here, there)


def test_new_dates_for_a_one_way_rental(boss, me, here, there):
    v = add(boss, here)
    r = me(CREATE, {"v": v, **days(4, 6), "d": there})["createReservation"]
    moved = me(CHANGE, {"n": r["confirmationCode"], **days(5, 8)})["changeReservationDates"]
    assert (moved["dropoffLocation"], shown(moved)) == (r["dropoffLocation"], price(5000, 3, one_way=True))
    assert not is_free(me, v, days(50, 51)) and is_free(me, v, days(4, 5))
    me(CREATE, {"v": v, **days(2, 4)})
    assert me.error_code(CHANGE, {"n": r["confirmationCode"], **days(0, 1)}) == "VEHICLE_UNAVAILABLE", "there is a later one now"
    assert me(MINE, {"n": r["confirmationCode"]})["reservation"] == moved


def test_a_one_way_rental_and_a_later_booking_at_the_same_time_one_wins(boss, me, here, there):
    for _ in range(5):
        v = add(boss, here)
        calls = [lambda: me.raw(CREATE, {"v": v, **days(0, 2), "d": there}), lambda: me.raw(CREATE, {"v": v, **days(5, 6)})] * 3
        with ThreadPoolExecutor(6) as pool:
            answers = list(pool.map(lambda call: call(), calls))
        assert [a["errors"][0]["extensions"]["code"] for a in answers if a.get("errors")] == ["VEHICLE_UNAVAILABLE"] * 5, answers


def test_six_returns_at_the_same_time_move_the_vehicle_once(boss, counter, me, here, there):
    v = add(boss, here)
    r = me(CREATE, {"v": v, **days(0, 1), "d": there})["createReservation"]
    counter(PICK_UP, {"n": r["confirmationCode"]})
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(lambda _: counter.raw(RETURN, {"n": r["confirmationCode"]}), range(6)))
    assert sum(not a.get("errors") for a in answers) == 1, answers
    assert where(me, v) == there
    again = me(CREATE, {"v": v, **days(2, 3), "d": here})["createReservation"]  # and back
    counter(PICK_UP, {"n": again["confirmationCode"]})
    counter(RETURN, {"n": again["confirmationCode"]})
    assert counter.error_code(RETURN, {"n": r["confirmationCode"]}) == "INVALID_TRANSITION"
    assert where(me, v) == here
