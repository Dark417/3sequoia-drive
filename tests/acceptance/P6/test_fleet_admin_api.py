"""P6 exit criteria (Requirements F1.6, F1.7, F4.3, F6.1 to F6.4; rules in docs/Tasks.md section 8; contracts/graphql).

Business calls go through graphql-gateway, as ui-web does. Every test that books makes its own location and vehicles, so no
two tests (and no earlier phase) can hold the same vehicle. Times in the past are set in the database (`conftest.set_time`).
"""
import random
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from conftest import new_customer, set_time

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
CLASSES = ["ECONOMY", "COMPACT", "MIDSIZE", "FULLSIZE", "SUV", "LUXURY", "MINIVAN", "TRUCK"]
VEHICLE = " id make model year vehicleClass seats transmission dailyRateCents ownDailyRateCents retiredAt location { id code } "
LOCATION = " id code name city state openingHours "
MONEY = " days dailyRateCents subtotalCents taxCents totalCents "
RESERVATION = " id confirmationCode status pickupAt returnAt bookedClass createdAt" + MONEY + "vehicle { id } "

ADD_VEHICLE = "mutation($i: VehicleInput!) { addVehicle(input: $i) {" + VEHICLE + "} }"
UPDATE_VEHICLE = "mutation($id: ID!, $i: VehicleInput!) { updateVehicle(id: $id, input: $i) {" + VEHICLE + "} }"
RETIRE = "mutation($id: ID!) { retireVehicle(id: $id) {" + VEHICLE + "} }"
RESTORE = "mutation($id: ID!) { restoreVehicle(id: $id) {" + VEHICLE + "} }"
ADMIN_VEHICLES = "{ adminVehicles {" + VEHICLE + "} }"
ONE_VEHICLE = "query($id: ID!) { vehicle(id: $id) {" + VEHICLE + "} }"
ADD_LOCATION = "mutation($i: LocationInput!) { addLocation(input: $i) {" + LOCATION + "} }"
UPDATE_LOCATION = "mutation($id: ID!, $i: LocationInput!) { updateLocation(id: $id, input: $i) {" + LOCATION + "} }"
LOCATIONS = "{ locations {" + LOCATION + "} }"
SET_RATE = """mutation($l: ID!, $c: VehicleClass!, $r: Int!) {
  setClassRate(locationId: $l, vehicleClass: $c, dailyRateCents: $r) { location { id } vehicleClass dailyRateCents } }"""
CLEAR_RATE = "mutation($l: ID!, $c: VehicleClass!) { clearClassRate(locationId: $l, vehicleClass: $c) }"
RATES = "{ classRates { location { id code } vehicleClass dailyRateCents } }"
MAINTENANCE = " id startAt endAt vehicle { id } "
ADD_MAINTENANCE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { addMaintenance(vehicleId: $v, startAt: $p, endAt: $r) {" + MAINTENANCE + "} }"
END_MAINTENANCE = "mutation($id: ID!) { endMaintenance(id: $id) }"
LIST_MAINTENANCE = "{ maintenance {" + MAINTENANCE + "} }"
SEARCH = """query($l: ID, $c: VehicleClass, $p: DateTime, $r: DateTime, $s: Int, $t: Transmission, $o: VehicleSort) {
  vehicles(locationId: $l, vehicleClass: $c, pickupAt: $p, returnAt: $r, minSeats: $s, transmission: $t, sort: $o) {""" + VEHICLE + "} }"
OFFERS = """query($l: ID!, $p: DateTime!, $r: DateTime!) { classOffers(locationId: $l, pickupAt: $p, returnAt: $r) {
  vehicleClass dailyRateCents location { id } example { id } } }"""

QUOTE = "query($v: ID!, $p: DateTime!, $r: DateTime!) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r) {" + MONEY + "} }"
QUOTE_CLASS = """query($l: ID!, $c: VehicleClass!, $p: DateTime!, $r: DateTime!) {
  quoteClass(locationId: $l, vehicleClass: $c, pickupAt: $p, returnAt: $r) { pickupAt returnAt vehicle { id }""" + MONEY + "} }"
QUOTE_CHANGE = "query($n: String!, $p: DateTime!, $r: DateTime!) { quoteChange(confirmationCode: $n, pickupAt: $p, returnAt: $r) { pickupAt returnAt vehicle { id }" + MONEY + "} }"
CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) {" + RESERVATION + "} }"
CREATE_CLASS = """mutation($l: ID!, $c: VehicleClass!, $p: DateTime!, $r: DateTime!) {
  createClassReservation(locationId: $l, vehicleClass: $c, pickupAt: $p, returnAt: $r) {""" + RESERVATION + "} }"
CHANGE = "mutation($n: String!, $p: DateTime!, $r: DateTime!) { changeReservationDates(confirmationCode: $n, pickupAt: $p, returnAt: $r) {" + RESERVATION + "} }"
CANCEL = "mutation($n: String!) { cancelReservation(confirmationCode: $n) { status } }"
MINE = "query($n: String!) { reservation(confirmationCode: $n) {" + RESERVATION + "} }"
PICK_UP = "mutation($n: String!, $v: ID) { pickUp(confirmationCode: $n, odometer: 100, fuel: 8, vehicleId: $v) {" + RESERVATION + "} }"
RETURN = "mutation($n: String!) { returnVehicle(confirmationCode: $n, odometer: 200, fuel: 8) { status finalTotalCents } }"
PROFILE = "mutation($i: ProfileInput!) { updateProfile(input: $i) { id } }"


def z(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


START = datetime(2040, 3, 4, 10, tzinfo=timezone.utc)


def days(first: int, last: int) -> dict:
    """[START + first days, START + last days)."""
    return {"p": z(START + first * DAY), "r": z(START + last * DAY)}


def money(rate: int, n: int) -> dict:
    subtotal = rate * n
    tax = (subtotal * 825 + 5000) // 10000
    return {"days": n, "dailyRateCents": rate, "subtotalCents": subtotal, "taxCents": tax, "totalCents": subtotal + tax}


def price(r: dict) -> dict:
    return {k: r[k] for k in ("days", "dailyRateCents", "subtotalCents", "taxCents", "totalCents")}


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
    return {"code": code, "name": "Test Branch", "city": "Waco", "state": "TX", "openingHours": "Mon-Fri 08:00-18:00", **change}


@pytest.fixture
def branch(boss) -> str:
    """The id of a location of this test only."""
    return boss(ADD_LOCATION, {"i": location_input()})["addLocation"]["id"]


def vehicle_input(location_id: str, **change) -> dict:
    return {"make": "Toyota", "model": "Camry", "year": 2025, "vehicleClass": "MIDSIZE", "seats": 5, "transmission": "AUTOMATIC",
            "dailyRateCents": 5000, "locationId": location_id, **change}


def add(boss, location_id: str, **change) -> str:
    return boss(ADD_VEHICLE, {"i": vehicle_input(location_id, **change)})["addVehicle"]["id"]


def found(gql, location_id: str, **filters) -> list[str]:
    return [v["id"] for v in gql(SEARCH, {"l": location_id, **filters})["vehicles"]]


def is_free(gql, vehicle_id: str, window: dict) -> bool:
    return vehicle_id in {v["id"] for v in gql(SEARCH, window)["vehicles"]}


# --- who may do it -------------------------------------------------------------------------

def test_admin_operations_are_closed_to_everyone_else(boss, counter, me, anon_gw, branch):
    v = add(boss, branch)
    before = boss(ADMIN_VEHICLES), boss(LOCATIONS), boss(RATES)
    operations = [
        (ADD_VEHICLE, {"i": vehicle_input("no such", seats=0)}), (UPDATE_VEHICLE, {"id": v, "i": vehicle_input(branch, model="X")}),
        (RETIRE, {"id": v}), (RESTORE, {"id": v}), (ADD_LOCATION, {"i": location_input(code="")}),
        (UPDATE_LOCATION, {"id": branch, "i": location_input()}), (SET_RATE, {"l": branch, "c": "SUV", "r": 5000}),
        (CLEAR_RATE, {"l": branch, "c": "SUV"}), (ADD_MAINTENANCE, {"v": v, **days(0, 1)}), (END_MAINTENANCE, {"id": "1"}),
        (ADMIN_VEHICLES, {}), (RATES, {}), (LIST_MAINTENANCE, {}),
    ]
    for who, expected in ((anon_gw, "UNAUTHENTICATED"), (me, "FORBIDDEN"), (counter, "FORBIDDEN")):
        for query, variables in operations:
            assert who.error_code(query, variables) == expected, query
    assert (boss(ADMIN_VEHICLES), boss(LOCATIONS), boss(RATES)) == before
    assert is_free(boss, v, days(0, 1))


def test_an_admin_can_work_at_the_counter(boss, me, branch):
    r = me(CREATE, {"v": add(boss, branch), **days(0, 1)})["createReservation"]
    assert boss(PICK_UP, {"n": r["confirmationCode"]})["pickUp"]["status"] == "ACTIVE"


# --- F1.6: sort and filters ----------------------------------------------------------------

def test_sort_by_price_with_ties_by_id(boss, gw, branch):
    ids = [add(boss, branch, dailyRateCents=r) for r in (7000, 5000, 7000, 3000)]
    a, b, c, d = ids
    assert found(gw, branch) == ids
    assert found(gw, branch, o="PRICE_ASC") == [d, b, a, c]
    assert found(gw, branch, o="PRICE_DESC") == [a, c, b, d]


def test_seats_and_transmission_combine_with_the_other_filters(boss, gw, branch):
    small = add(boss, branch, seats=4, transmission="MANUAL", vehicleClass="ECONOMY")
    five = add(boss, branch, seats=5)
    seven = add(boss, branch, seats=7, vehicleClass="SUV", dailyRateCents=4000)
    assert found(gw, branch, s=5) == [five, seven]
    assert found(gw, branch, s=7) == [seven]
    assert found(gw, branch, s=8) == []
    assert found(gw, branch, s=0) == found(gw, branch, s=-1) == [small, five, seven]
    assert found(gw, branch, t="MANUAL") == [small]
    assert found(gw, branch, t="AUTOMATIC", s=5, o="PRICE_ASC") == [seven, five]
    assert found(gw, branch, t="AUTOMATIC", s=5, c="SUV") == [seven]
    boss(ADD_MAINTENANCE, {"v": seven, **days(0, 2)})
    assert found(gw, branch, s=5, **days(1, 3)) == [five]


# --- F6.1: vehicles ------------------------------------------------------------------------

def test_a_new_vehicle_can_be_found_and_booked_at_once(boss, me, branch):
    v = boss(ADD_VEHICLE, {"i": vehicle_input(branch, make="  Toyota ")})["addVehicle"]
    expected = {**vehicle_input(branch), "ownDailyRateCents": 5000, "retiredAt": None}
    del expected["locationId"]
    assert {k: v[k] for k in expected} == expected and v["location"]["id"] == branch
    assert me(ONE_VEHICLE, {"id": v["id"]})["vehicle"] == v
    assert me(SEARCH, {"l": branch, **days(0, 3)})["vehicles"] == [v]
    r = me(CREATE, {"v": v["id"], **days(0, 3)})["createReservation"]
    assert price(r) == money(5000, 3) and r["bookedClass"] is None


BAD_VEHICLES = [
    {"make": ""}, {"make": "   "}, {"make": "x" * 51}, {"make": "a\nb"}, {"model": ""}, {"model": "x" * 51},
    {"year": 1989}, {"year": 2101}, {"seats": 0}, {"seats": 16}, {"dailyRateCents": 99}, {"dailyRateCents": 1_000_001},
    {"locationId": "999999999"}, {"locationId": "abc"}, {"locationId": ""},
]


@pytest.mark.parametrize("change", BAD_VEHICLES, ids=lambda c: "-".join(f"{k}:{str(v)[:12]!r}" for k, v in c.items()))
def test_an_invalid_vehicle_saves_nothing(boss, branch, change):
    v = boss(ADD_VEHICLE, {"i": vehicle_input(branch)})["addVehicle"]
    count = len(boss(ADMIN_VEHICLES)["adminVehicles"])
    assert boss.error_code(ADD_VEHICLE, {"i": vehicle_input(branch, **change)}) == "INVALID_VEHICLE"
    assert boss.error_code(UPDATE_VEHICLE, {"id": v["id"], "i": vehicle_input(branch, **change)}) == "INVALID_VEHICLE"
    assert len(boss(ADMIN_VEHICLES)["adminVehicles"]) == count
    assert boss(ONE_VEHICLE, {"id": v["id"]})["vehicle"] == v


def test_vehicle_limits_are_inclusive(boss, branch):
    for edge in ({"make": "é" * 50, "model": "m", "year": 1990, "seats": 1, "dailyRateCents": 100},
                 {"model": "x" * 50, "year": 2100, "seats": 15, "dailyRateCents": 1_000_000}):
        v = boss(ADD_VEHICLE, {"i": vehicle_input(branch, **edge)})["addVehicle"]
        assert {k: v[k] for k in edge} == edge


def test_unknown_vehicles(boss, branch):
    for bad in ("999999999", "abc", "", "007"):
        assert boss.error_code(UPDATE_VEHICLE, {"id": bad, "i": vehicle_input(branch)}) == "VEHICLE_NOT_FOUND", bad
        assert boss.error_code(RETIRE, {"id": bad}) == "VEHICLE_NOT_FOUND", bad
        assert boss.error_code(RESTORE, {"id": bad}) == "VEHICLE_NOT_FOUND", bad
        assert boss.error_code(ADD_MAINTENANCE, {"v": bad, **days(0, 1)}) == "VEHICLE_NOT_FOUND", bad
    assert boss.error_code(UPDATE_VEHICLE, {"id": "999999999", "i": vehicle_input(branch, seats=0)}) == "INVALID_VEHICLE"


def test_a_retired_vehicle_is_gone_from_search_and_cannot_be_booked(boss, me, branch):
    v, other = add(boss, branch), add(boss, branch, vehicleClass="SUV")
    assert found(me, branch, **days(0, 2)) == [v, other]  # the customer sees it, then it is retired
    before = datetime.now(timezone.utc).replace(microsecond=0)
    gone = boss(RETIRE, {"id": v})["retireVehicle"]
    assert z(before) <= gone["retiredAt"] <= z(datetime.now(timezone.utc))
    assert me.error_code(CREATE, {"v": v, **days(0, 2)}) == "VEHICLE_UNAVAILABLE"
    assert me("{ reservations { id } }")["reservations"] == []
    assert found(me, branch) == found(me, branch, **days(0, 2)) == found(me, branch, o="PRICE_ASC") == [other]
    assert [o["vehicleClass"] for o in me(OFFERS, {"l": branch, **days(0, 2)})["classOffers"]] == ["SUV"]
    assert me.error_code(CREATE_CLASS, {"l": branch, "c": "MIDSIZE", **days(0, 2)}) == "CLASS_UNAVAILABLE"
    assert me(ONE_VEHICLE, {"id": v})["vehicle"] == gone
    assert gone in boss(ADMIN_VEHICLES)["adminVehicles"]
    assert boss(RETIRE, {"id": v})["retireVehicle"] == gone, "again: nothing changes"

    back = boss(RESTORE, {"id": v})["restoreVehicle"]
    assert back == {**gone, "retiredAt": None} == boss(RESTORE, {"id": v})["restoreVehicle"]
    assert found(me, branch) == [v, other]
    assert me(CREATE, {"v": v, **days(0, 2)})["createReservation"]["status"] == "CONFIRMED"


def test_retiring_leaves_the_reservations_alone(boss, counter, me, branch):
    v = add(boss, branch)
    first, second, third = (me(CREATE, {"v": v, **days(n, n + 1)})["createReservation"] for n in (0, 1, 2))
    boss(RETIRE, {"id": v})
    named = me("{ reservations { confirmationCode vehicle { id make model location { code } } } }")["reservations"]
    assert len(named) == 3 and all(r["vehicle"]["id"] == v and r["vehicle"]["make"] == "Toyota" for r in named)
    assert me(MINE, {"n": first["confirmationCode"]})["reservation"] == first
    assert counter(PICK_UP, {"n": first["confirmationCode"]})["pickUp"]["status"] == "ACTIVE"
    assert counter(RETURN, {"n": first["confirmationCode"]})["returnVehicle"]["status"] == "COMPLETED"
    assert me(CANCEL, {"n": second["confirmationCode"]})["cancelReservation"]["status"] == "CANCELLED"
    assert me.error_code(CHANGE, {"n": third["confirmationCode"], **days(5, 6)}) == "VEHICLE_UNAVAILABLE"
    assert me(MINE, {"n": third["confirmationCode"]})["reservation"] == third


def test_class_and_location_are_fixed_while_the_vehicle_is_booked(boss, me, branch):
    elsewhere = boss(ADD_LOCATION, {"i": location_input()})["addLocation"]["id"]
    v = add(boss, branch)
    r = me(CREATE, {"v": v, **days(0, 1)})["createReservation"]
    before = boss(ONE_VEHICLE, {"id": v})["vehicle"]
    for change in ({"vehicleClass": "SUV"}, {"locationId": elsewhere}, {"vehicleClass": "SUV", "model": "RAV4"}):
        assert boss.error_code(UPDATE_VEHICLE, {"id": v, "i": {**vehicle_input(branch), **change}}) == "VEHICLE_HAS_BOOKINGS"
    assert boss(ONE_VEHICLE, {"id": v})["vehicle"] == before
    other = boss(UPDATE_VEHICLE, {"id": v, "i": vehicle_input(branch, model="Camry XLE", seats=4, dailyRateCents=9000)})["updateVehicle"]
    assert (other["model"], other["seats"], other["dailyRateCents"]) == ("Camry XLE", 4, 9000)
    assert me(MINE, {"n": r["confirmationCode"]})["reservation"] == r, "the price of a reservation is fixed"
    me(CANCEL, {"n": r["confirmationCode"]})
    boss(ADD_MAINTENANCE, {"v": v, **days(0, 1)})  # maintenance is not a booking
    moved = boss(UPDATE_VEHICLE, {"id": v, "i": vehicle_input(elsewhere, vehicleClass="SUV")})["updateVehicle"]
    assert (moved["location"]["id"], moved["vehicleClass"]) == (elsewhere, "SUV")
    assert found(me, elsewhere, c="SUV") == [v] and found(me, branch) == []


# --- F6.2: locations -----------------------------------------------------------------------

def test_add_and_update_a_location(boss, gw):
    i = location_input(name="  Waco  ")
    new = boss(ADD_LOCATION, {"i": i})["addLocation"]
    assert new == {**i, "name": "Waco", "id": new["id"]}
    everywhere = gw(LOCATIONS)["locations"]
    assert new in everywhere
    assert [x["code"] for x in everywhere] == sorted(x["code"] for x in everywhere)
    short = {"code": i["code"], "name": "Waco North", "city": "Waco", "state": "OK"}  # left out: cleared
    changed = boss(UPDATE_LOCATION, {"id": new["id"], "i": short})["updateLocation"]
    assert changed == {**short, "id": new["id"], "openingHours": None}
    assert changed in gw(LOCATIONS)["locations"]
    v = add(boss, new["id"])
    q = "query($id: ID!) { vehicle(id: $id) { location {" + LOCATION + "} } }"
    assert gw(q, {"id": v})["vehicle"]["location"] == changed


def test_a_seeded_location_has_no_opening_hours(gw):
    assert next(x for x in gw(LOCATIONS)["locations"] if x["code"] == "DFW")["openingHours"] is None


@pytest.mark.parametrize("change", [
    {"code": ""}, {"code": "A"}, {"code": "ABCDEFGHI"}, {"code": "dfx"}, {"code": " ABC"}, {"code": "A-B"}, {"code": "ÄBC"},
    {"name": " "}, {"name": "x" * 101}, {"city": ""}, {"city": "a\tb"}, {"state": "T"}, {"state": "tx"}, {"state": "TEX"},
    {"openingHours": ""}, {"openingHours": "x" * 201}, {"openingHours": "Mon\nTue"},
], ids=lambda c: "-".join(f"{k}:{v[:12]!r}" for k, v in c.items()))
def test_an_invalid_location_saves_nothing(boss, branch, change):
    before = boss(LOCATIONS)
    assert boss.error_code(ADD_LOCATION, {"i": location_input(**change)}) == "INVALID_LOCATION"
    assert boss.error_code(UPDATE_LOCATION, {"id": branch, "i": location_input(**change)}) == "INVALID_LOCATION"
    assert boss(LOCATIONS) == before


def test_location_codes_are_unique(boss, branch):
    before = boss(LOCATIONS)
    assert boss.error_code(ADD_LOCATION, {"i": location_input(code="DFW")}) == "LOCATION_CODE_TAKEN"
    assert boss.error_code(UPDATE_LOCATION, {"id": branch, "i": location_input(code="DFW")}) == "LOCATION_CODE_TAKEN"
    assert boss(LOCATIONS) == before
    for bad in ("999999999", "abc"):
        assert boss.error_code(UPDATE_LOCATION, {"id": bad, "i": location_input()}) == "LOCATION_NOT_FOUND"


def test_of_two_locations_with_one_code_at_the_same_time_one_is_saved(boss):
    i = location_input()
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: boss.raw(ADD_LOCATION, {"i": i}), range(8)))
    lost = [a["errors"][0]["extensions"]["code"] for a in answers if a.get("errors")]
    assert lost == ["LOCATION_CODE_TAKEN"] * 7, answers


# --- F6.3: class rates ---------------------------------------------------------------------

def test_a_class_rate_is_the_price_everywhere_and_for_new_reservations_only(boss, me, branch):
    v, w = add(boss, branch), add(boss, branch, dailyRateCents=4000)
    suv = add(boss, branch, vehicleClass="SUV", dailyRateCents=6000)
    old = me(CREATE, {"v": v, **days(0, 2)})["createReservation"]
    at = days(10, 13)
    rate = boss(SET_RATE, {"l": branch, "c": "MIDSIZE", "r": 6500})["setClassRate"]
    assert rate == {"location": {"id": branch}, "vehicleClass": "MIDSIZE", "dailyRateCents": 6500}
    rows = {x["id"]: (x["dailyRateCents"], x["ownDailyRateCents"]) for x in me(SEARCH, {"l": branch})["vehicles"]}
    assert rows == {v: (6500, 5000), w: (6500, 4000), suv: (6000, 6000)}
    one = me(ONE_VEHICLE, {"id": w})["vehicle"]
    assert (one["dailyRateCents"], one["ownDailyRateCents"]) == (6500, 4000)
    assert found(me, branch, o="PRICE_ASC") == [suv, v, w], "sorted by the price shown"
    assert me(QUOTE, {"v": w, **at})["quote"] == money(6500, 3)
    assert price(me(CREATE, {"v": w, **at})["createReservation"]) == money(6500, 3)
    assert me(MINE, {"n": old["confirmationCode"]})["reservation"] == old

    boss(SET_RATE, {"l": branch, "c": "MIDSIZE", "r": 100})  # replaced, not added
    mine = [x for x in boss(RATES)["classRates"] if x["location"]["id"] == branch]
    assert [(x["vehicleClass"], x["dailyRateCents"]) for x in mine] == [("MIDSIZE", 100)]
    assert boss(CLEAR_RATE, {"l": branch, "c": "MIDSIZE"})["clearClassRate"] is True
    assert boss(CLEAR_RATE, {"l": branch, "c": "MIDSIZE"})["clearClassRate"] is False
    assert me(QUOTE, {"v": w, **at})["quote"] == money(4000, 3)


def test_class_rates_are_checked_and_listed_in_order(boss, branch):
    for bad in (99, 0, -1, 1_000_001):
        assert boss.error_code(SET_RATE, {"l": branch, "c": "SUV", "r": bad}) == "INVALID_RATE"
    for bad in ("999999999", "abc"):
        assert boss.error_code(SET_RATE, {"l": bad, "c": "SUV", "r": 5000}) == "LOCATION_NOT_FOUND"
        assert boss.error_code(CLEAR_RATE, {"l": bad, "c": "SUV"}) == "LOCATION_NOT_FOUND"
    for c in ("TRUCK", "SUV", "ECONOMY"):
        boss(SET_RATE, {"l": branch, "c": c, "r": 1_000_000})
    rates = [(x["location"]["code"], CLASSES.index(x["vehicleClass"])) for x in boss(RATES)["classRates"]]
    assert rates == sorted(rates)


# --- F6.4: maintenance ---------------------------------------------------------------------

def test_maintenance_takes_the_vehicle_off_the_road_for_its_window_only(boss, me, branch):
    v = add(boss, branch)
    m = boss(ADD_MAINTENANCE, {"v": v, **days(1, 3)})["addMaintenance"]
    assert m == {"id": m["id"], "vehicle": {"id": v}, "startAt": days(1, 3)["p"], "endAt": days(1, 3)["r"]}
    assert m in boss(LIST_MAINTENANCE)["maintenance"]
    assert not is_free(me, v, days(2, 4))
    assert me.error_code(CREATE, {"v": v, **days(2, 4)}) == "VEHICLE_UNAVAILABLE"
    for touching in (days(0, 1), days(3, 4)):
        assert me(CREATE, {"v": v, **touching})["createReservation"]["status"] == "CONFIRMED"
    assert boss(END_MAINTENANCE, {"id": m["id"]})["endMaintenance"] is True
    assert m not in boss(LIST_MAINTENANCE)["maintenance"]
    assert me(CREATE, {"v": v, **days(1, 3)})["createReservation"]["status"] == "CONFIRMED"
    assert boss(END_MAINTENANCE, {"id": m["id"]})["endMaintenance"] is False


def test_maintenance_over_bookings_is_refused_and_names_them(boss, me, branch):
    v = add(boss, branch)
    late = me(CREATE, {"v": v, **days(4, 6)})["createReservation"]
    early = me(CREATE, {"v": v, **days(0, 2)})["createReservation"]
    outside = me(CREATE, {"v": v, **days(8, 9)})["createReservation"]

    def conflict(window: dict) -> list[str]:
        error = boss.raw(ADD_MAINTENANCE, {"v": v, **window})["errors"][0]["extensions"]
        assert error["code"] == "MAINTENANCE_CONFLICT"
        return error["confirmationCodes"]

    assert conflict(days(1, 8)) == [early["confirmationCode"], late["confirmationCode"]]
    assert not any(m["vehicle"]["id"] == v for m in boss(LIST_MAINTENANCE)["maintenance"])
    me(CHANGE, {"n": late["confirmationCode"], **days(10, 12)})  # the code follows the reservation to its new dates
    assert conflict(days(9, 11)) == [late["confirmationCode"]]
    boss(ADD_MAINTENANCE, {"v": v, **days(2, 4)})
    assert conflict(days(3, 5)) == [], "only maintenance is in the way"
    assert outside["status"] == "CONFIRMED"


def test_maintenance_dates_and_ids(boss, me, branch):
    v = add(boss, branch)
    assert boss.error_code(ADD_MAINTENANCE, {"v": v, "p": days(1, 2)["p"], "r": days(1, 2)["p"]}) == "INVALID_DATES"
    assert boss.error_code(ADD_MAINTENANCE, {"v": v, "p": days(1, 2)["r"], "r": days(1, 2)["p"]}) == "INVALID_DATES"
    fraction = days(1, 2)["p"].replace("Z", ".400Z"), days(1, 2)["p"].replace("Z", ".900Z")
    assert boss.error_code(ADD_MAINTENANCE, {"v": v, "p": fraction[0], "r": fraction[1]}) == "INVALID_DATES"
    for bad in ("999999999", "abc", ""):
        assert boss(END_MAINTENANCE, {"id": bad})["endMaintenance"] is False
    now = datetime.now(timezone.utc)
    over = boss(ADD_MAINTENANCE, {"v": v, "p": z(now - 3 * HOUR), "r": z(now - 2 * HOUR)})["addMaintenance"]
    running = boss(ADD_MAINTENANCE, {"v": v, "p": z(now - HOUR), "r": z(now + HOUR)})["addMaintenance"]
    mine = [m for m in boss(LIST_MAINTENANCE)["maintenance"] if m["vehicle"]["id"] == v]
    assert mine == [running] and over["id"] != running["id"]


def test_ending_maintenance_never_frees_a_booked_vehicle(boss, me, branch):
    """A reservation's hold and maintenance are rows of one table; the ids right around a maintenance are tried."""
    v = add(boss, branch)
    me(CREATE, {"v": v, **days(0, 1)})
    m = int(boss(ADD_MAINTENANCE, {"v": v, **days(1, 2)})["addMaintenance"]["id"])
    me(CREATE, {"v": v, **days(2, 3)})
    for near in (m - 1, m + 1):
        assert boss(END_MAINTENANCE, {"id": str(near)})["endMaintenance"] is False
    assert not is_free(me, v, days(0, 1)) and not is_free(me, v, days(2, 3))


def test_maintenance_and_bookings_race_for_the_same_days_and_one_wins(boss, me, branch):
    for _ in range(5):
        v = add(boss, branch)
        calls = [lambda: boss.raw(ADD_MAINTENANCE, {"v": v, **days(0, 2)}), lambda: me.raw(CREATE, {"v": v, **days(1, 3)})] * 3
        with ThreadPoolExecutor(6) as pool:
            answers = list(pool.map(lambda call: call(), calls))
        assert sum(not a.get("errors") for a in answers) == 1, answers
        codes = {a["errors"][0]["extensions"]["code"] for a in answers if a.get("errors")}
        assert codes <= {"MAINTENANCE_CONFLICT", "VEHICLE_UNAVAILABLE"}


# --- F4.3: change the dates ----------------------------------------------------------------

def test_change_the_dates(boss, me, branch):
    v = add(boss, branch)
    r = me(CREATE, {"v": v, **days(0, 3)})["createReservation"]
    boss(SET_RATE, {"l": branch, "c": "MIDSIZE", "r": 9900})  # card D2: the rate of the reservation stays
    new = days(1, 6)  # overlaps its own old dates
    q = me(QUOTE_CHANGE, {"n": r["confirmationCode"], **new})["quoteChange"]
    assert q == {"pickupAt": new["p"], "returnAt": new["r"], "vehicle": {"id": v}, **money(5000, 5)}
    assert me(MINE, {"n": r["confirmationCode"]})["reservation"] == r, "a quote changes nothing"
    changed = me(CHANGE, {"n": r["confirmationCode"], **new})["changeReservationDates"]
    assert changed == {**r, "pickupAt": new["p"], "returnAt": new["r"], **money(5000, 5)}
    assert me(MINE, {"n": r["confirmationCode"]})["reservation"] == changed
    assert is_free(me, v, days(0, 1)) and not is_free(me, v, days(5, 6))
    assert me(CREATE, {"v": v, **days(0, 1)})["createReservation"]["status"] == "CONFIRMED"

    again = me(CHANGE, {"n": r["confirmationCode"], **days(2, 4)})["changeReservationDates"]
    assert price(again) == money(5000, 2)
    assert is_free(me, v, days(1, 2)) and is_free(me, v, days(4, 6)) and not is_free(me, v, days(2, 4))
    me(CANCEL, {"n": r["confirmationCode"]})
    assert is_free(me, v, days(1, 6)), "a cancel after two changes leaves no hold behind"


def test_dates_that_are_taken_leave_the_reservation_as_it_was(boss, me, anon_gw, branch):
    v = add(boss, branch)
    other = anon_gw.as_user(new_customer()["token"])
    r = me(CREATE, {"v": v, **days(0, 2)})["createReservation"]
    other(CREATE, {"v": v, **days(3, 5)})
    boss(ADD_MAINTENANCE, {"v": v, **days(7, 8)})
    for taken in (days(1, 4), days(3, 5), days(6, 9)):
        assert me.error_code(CHANGE, {"n": r["confirmationCode"], **taken}) == "VEHICLE_UNAVAILABLE"
        assert me(MINE, {"n": r["confirmationCode"]})["reservation"] == r
    assert not is_free(me, v, days(0, 1)) and not is_free(me, v, days(1, 2))
    assert is_free(me, v, days(2, 3)) and is_free(me, v, days(6, 7)), "no hold of a failed change stays"
    assert me(CHANGE, {"n": r["confirmationCode"], **days(1, 3)})["changeReservationDates"]["status"] == "CONFIRMED"


def test_the_rules_for_new_dates(boss, me, branch):
    v = add(boss, branch)
    r = me(CREATE, {"v": v, **days(0, 2)})["createReservation"]
    n, past = r["confirmationCode"], datetime.now(timezone.utc) - HOUR
    for query in (CHANGE, QUOTE_CHANGE):
        for who_code in (n, "SQ-NOPE00"):  # the dates come first
            assert me.error_code(query, {"n": who_code, "p": days(2, 3)["r"], "r": days(2, 3)["p"]}) == "INVALID_DATES"
            assert me.error_code(query, {"n": who_code, "p": z(past), "r": z(past + DAY)}) == "PICKUP_IN_PAST"
            assert me.error_code(query, {"n": who_code, "p": days(0, 1)["p"], "r": z(START + 30 * DAY + timedelta(seconds=1))}) == "RENTAL_TOO_LONG"
        assert me.error_code(query, {"n": "SQ-NOPE00", **days(2, 3)}) == "RESERVATION_NOT_FOUND"
    me(PROFILE, {"i": {"fullName": "Jane", "phone": "1", "licenseExpiresOn": days(1, 2)["p"][:10]}})
    assert me.error_code(CHANGE, {"n": n, **days(2, 3)}) == "LICENSE_EXPIRED"
    assert me(MINE, {"n": n})["reservation"] == r and is_free(me, v, days(2, 3))
    assert me(CHANGE, {"n": n, **days(1, 3)})["changeReservationDates"]["pickupAt"] == days(1, 3)["p"]


def test_only_the_owner_and_only_before_the_pick_up(boss, counter, me, anon_gw, branch):
    v = add(boss, branch)
    stranger = anon_gw.as_user(new_customer()["token"])
    made = [me(CREATE, {"v": v, **days(n, n + 1)})["createReservation"]["confirmationCode"] for n in range(5)]
    mine, active, completed, cancelled, started = made
    for query in (CHANGE, QUOTE_CHANGE):
        assert anon_gw.error_code(query, {"n": mine, **days(8, 9)}) == "UNAUTHENTICATED"
        assert stranger.error_code(query, {"n": mine, **days(8, 9)}) == "RESERVATION_NOT_FOUND"
    counter(PICK_UP, {"n": completed})
    counter(RETURN, {"n": completed})
    counter(PICK_UP, {"n": active})
    me(CANCEL, {"n": cancelled})
    set_time(started, "pickup_at", timedelta(minutes=5))
    for code in (active, completed, cancelled, started):
        before = me(MINE, {"n": code})["reservation"]
        for query in (CHANGE, QUOTE_CHANGE):
            assert me.error_code(query, {"n": code, **days(8, 9)}) == "CANNOT_CHANGE", before["status"]
        assert me(MINE, {"n": code})["reservation"] == before
    assert is_free(me, v, days(8, 9))


def test_a_no_show_after_a_change_frees_the_new_dates(boss, counter, me, branch):
    v = add(boss, branch)
    r = me(CREATE, {"v": v, **days(0, 1)})["createReservation"]
    me(CHANGE, {"n": r["confirmationCode"], **days(2, 4)})
    set_time(r["confirmationCode"], "pickup_at", 25 * HOUR)
    counter("mutation { markNoShows }")
    for _ in range(50):  # the job of every minute may be releasing it right now
        if is_free(me, v, days(2, 4)):
            break
        time.sleep(0.1)
    assert is_free(me, v, days(2, 4))


def test_change_and_cancel_at_the_same_time_leave_no_hold_and_lose_none(boss, me, branch):
    for _ in range(8):
        v = add(boss, branch)
        n = me(CREATE, {"v": v, **days(0, 2)})["createReservation"]["confirmationCode"]
        calls = [lambda: me.raw(CHANGE, {"n": n, **days(1, 4)}), lambda: me.raw(CANCEL, {"n": n}), lambda: me.raw(CHANGE, {"n": n, **days(5, 6)})]
        with ThreadPoolExecutor(3) as pool:
            answers = list(pool.map(lambda call: call(), calls))
        codes = {(a["errors"][0].get("extensions") or {}).get("code") for a in answers if a.get("errors")}
        assert codes <= {"CANNOT_CHANGE", "CANNOT_CANCEL", "VEHICLE_UNAVAILABLE"}, answers
        r = me(MINE, {"n": n})["reservation"]
        if r["status"] == "CANCELLED":
            assert is_free(me, v, days(0, 6)), "a spare hold is left"
        else:
            window = {"p": r["pickupAt"], "r": r["returnAt"]}
            assert not is_free(me, v, window), "a live reservation without a hold"
            me(CANCEL, {"n": n})
            assert is_free(me, v, days(0, 6)), "a spare hold is left"


def test_two_changes_at_the_same_time_leave_one_hold(boss, me, branch):
    v = add(boss, branch)
    n = me(CREATE, {"v": v, **days(0, 1)})["createReservation"]["confirmationCode"]
    with ThreadPoolExecutor(5) as pool:
        answers = list(pool.map(lambda k: me.raw(CHANGE, {"n": n, **days(2 * k, 2 * k + 1)}), range(1, 6)))
    assert any(not a.get("errors") for a in answers), answers
    r = me(MINE, {"n": n})["reservation"]
    taken = [k for k in range(12) if not is_free(me, v, days(k, k + 1))]
    assert [days(k, k + 1)["p"] for k in taken] == [r["pickupAt"]]


def test_the_same_change_sent_twice_at_once_keeps_its_hold(boss, me, branch):
    for _ in range(5):
        v = add(boss, branch)
        n = me(CREATE, {"v": v, **days(0, 2)})["createReservation"]["confirmationCode"]
        with ThreadPoolExecutor(4) as pool:
            answers = list(pool.map(lambda _: me.raw(CHANGE, {"n": n, **days(3, 5)}), range(4)))
        assert any(not a.get("errors") for a in answers), answers
        assert me(MINE, {"n": n})["reservation"]["pickupAt"] == days(3, 5)["p"]
        assert not is_free(me, v, days(3, 4)) and not is_free(me, v, days(4, 5)), "the loser released the winner's hold"
        assert is_free(me, v, days(0, 3))


# --- F1.7: book by class -------------------------------------------------------------------

def test_class_offers(boss, gw, branch):
    cheap = add(boss, branch, dailyRateCents=4000)
    dear = add(boss, branch, dailyRateCents=5000)
    suv = add(boss, branch, vehicleClass="SUV", dailyRateCents=8000)
    eco = add(boss, branch, vehicleClass="ECONOMY", dailyRateCents=3000)

    def offers(window: dict, where: str = branch) -> list:
        return [(o["vehicleClass"], o["dailyRateCents"], o["example"]["id"]) for o in gw(OFFERS, {"l": where, **window})["classOffers"]]

    assert offers(days(0, 2)) == [("ECONOMY", 3000, eco), ("MIDSIZE", 4000, cheap), ("SUV", 8000, suv)]
    boss(ADD_MAINTENANCE, {"v": cheap, **days(1, 2)})
    boss(ADD_MAINTENANCE, {"v": suv, **days(1, 2)})
    assert offers(days(0, 2)) == [("ECONOMY", 3000, eco), ("MIDSIZE", 4000, dear)], "the rate does not depend on who is free"
    boss(SET_RATE, {"l": branch, "c": "MIDSIZE", "r": 4700})
    assert offers(days(0, 2))[1] == ("MIDSIZE", 4700, dear)
    assert offers(days(0, 2), "999999999") == offers(days(0, 2), "abc") == []
    assert gw.error_code(OFFERS, {"l": branch, "p": days(0, 1)["p"], "r": days(0, 1)["p"]}) == "INVALID_DATES"


def test_book_a_class(boss, me, anon_gw, branch):
    v = add(boss, branch, dailyRateCents=5000)
    add(boss, branch, dailyRateCents=4500)
    w = days(0, 3)
    at = {"l": branch, "c": "MIDSIZE", **w}
    q = anon_gw(QUOTE_CLASS, at)["quoteClass"]
    assert q == {"pickupAt": w["p"], "returnAt": w["r"], "vehicle": {"id": v}, **money(4500, 3)}
    r = me(CREATE_CLASS, at)["createClassReservation"]
    assert (r["status"], r["bookedClass"], r["vehicle"]["id"]) == ("CONFIRMED", "MIDSIZE", v)
    assert price(r) == money(4500, 3)
    assert me(MINE, {"n": r["confirmationCode"]})["reservation"] == r
    assert not is_free(me, v, w)


def test_a_class_can_sell_out_and_a_cancel_opens_it_again(boss, me, branch):
    for _ in range(2):
        add(boss, branch)
    at = {"l": branch, "c": "MIDSIZE", **days(0, 3)}
    first, second = (me(CREATE_CLASS, at)["createClassReservation"] for _ in range(2))
    assert first["vehicle"] != second["vehicle"]
    assert me.error_code(CREATE_CLASS, at) == "CLASS_UNAVAILABLE"
    assert me.error_code(QUOTE_CLASS, at) == "CLASS_UNAVAILABLE"
    assert me(CREATE_CLASS, {**at, **days(3, 4)})["createClassReservation"]["status"] == "CONFIRMED"
    me(CANCEL, {"n": first["confirmationCode"]})
    assert me(CREATE_CLASS, at)["createClassReservation"]["vehicle"] == first["vehicle"]


def test_counting_is_not_enough_one_vehicle_must_be_free_all_the_time(boss, me, branch):
    """P6 Plan 2.2: each day one of two vehicles is free, but none is free all week."""
    one, two = add(boss, branch), add(boss, branch)
    me(CREATE, {"v": one, **days(0, 2)})
    me(CREATE, {"v": two, **days(3, 5)})
    assert me.error_code(CREATE_CLASS, {"l": branch, "c": "MIDSIZE", **days(0, 5)}) == "CLASS_UNAVAILABLE"
    assert me(CREATE_CLASS, {"l": branch, "c": "MIDSIZE", **days(0, 3)})["createClassReservation"]["vehicle"] == {"id": two}
    assert me(CREATE_CLASS, {"l": branch, "c": "MIDSIZE", **days(2, 5)})["createClassReservation"]["vehicle"] == {"id": one}


def test_the_rules_for_booking_a_class(boss, me, anon_gw, branch):
    add(boss, branch)
    at = {"l": branch, "c": "MIDSIZE", **days(0, 1)}
    assert anon_gw.error_code(CREATE_CLASS, at) == "UNAUTHENTICATED"
    past = datetime.now(timezone.utc) - HOUR
    me(PROFILE, {"i": {"fullName": "Jane", "phone": "1", "licenseExpiresOn": "2030-01-01"}})
    for query in (QUOTE_CLASS, CREATE_CLASS):
        for where in (branch, "999999999"):
            assert me.error_code(query, {**at, "l": where, "r": at["p"]}) == "INVALID_DATES"
            assert me.error_code(query, {**at, "l": where, "p": z(past)}) in ("PICKUP_IN_PAST", "RENTAL_TOO_LONG")
            assert me.error_code(query, {**at, "l": where, "p": z(past), "r": z(past + DAY)}) == "PICKUP_IN_PAST"
            assert me.error_code(query, {**at, "l": where, "r": z(START + 31 * DAY)}) == "RENTAL_TOO_LONG"
    assert me.error_code(CREATE_CLASS, {**at, "l": "999999999"}) == "LICENSE_EXPIRED"
    for nowhere in ({"l": "999999999"}, {"l": "abc"}, {"l": ""}, {"c": "TRUCK"}):
        assert anon_gw.error_code(QUOTE_CLASS, {**at, **nowhere}) == "CLASS_UNAVAILABLE", nowhere
    me(PROFILE, {"i": {"fullName": "Jane", "phone": "1"}})
    assert me.error_code(CREATE_CLASS, {**at, "c": "TRUCK"}) == "CLASS_UNAVAILABLE"
    assert me("{ reservations { id } }")["reservations"] == []


def test_twenty_at_once_for_three_vehicles_three_succeed(boss, me, branch):
    ids = {add(boss, branch) for _ in range(3)}
    at = {"l": branch, "c": "MIDSIZE", **days(0, 2)}
    with ThreadPoolExecutor(20) as pool:
        answers = list(pool.map(lambda _: me.raw(CREATE_CLASS, at), range(20)))
    won = [a["data"]["createClassReservation"]["vehicle"]["id"] for a in answers if not a.get("errors")]
    assert sorted(won) == sorted(ids), answers
    assert [a["errors"][0]["extensions"]["code"] for a in answers if a.get("errors")] == ["CLASS_UNAVAILABLE"] * 17


def test_change_the_dates_of_a_class_reservation(boss, me, branch):
    add(boss, branch)
    r = me(CREATE_CLASS, {"l": branch, "c": "MIDSIZE", **days(0, 2)})["createClassReservation"]
    changed = me(CHANGE, {"n": r["confirmationCode"], **days(1, 4)})["changeReservationDates"]
    assert (changed["bookedClass"], changed["vehicle"], price(changed)) == ("MIDSIZE", r["vehicle"], money(5000, 3))


# --- F1.7: swap at the counter -------------------------------------------------------------

def test_staff_swap_the_vehicle_of_a_class_reservation(boss, counter, me, branch):
    v, w = add(boss, branch), add(boss, branch, dailyRateCents=9000)
    r = me(CREATE_CLASS, {"l": branch, "c": "MIDSIZE", **days(0, 3)})["createClassReservation"]
    me(CHANGE, {"n": r["confirmationCode"], **days(1, 4)})
    out = counter(PICK_UP, {"n": r["confirmationCode"], "v": w})["pickUp"]
    assert (out["status"], out["vehicle"]["id"], out["bookedClass"], price(out)) == ("ACTIVE", w, "MIDSIZE", money(5000, 3))
    assert me(MINE, {"n": r["confirmationCode"]})["reservation"] == out
    assert is_free(me, v, days(0, 4)) and not is_free(me, w, days(1, 4))
    assert counter(RETURN, {"n": r["confirmationCode"]})["returnVehicle"]["status"] == "COMPLETED"


def test_swaps_that_are_refused_change_nothing(boss, counter, me, branch):
    elsewhere = boss(ADD_LOCATION, {"i": location_input()})["addLocation"]["id"]
    v, busy, retired = add(boss, branch), add(boss, branch), add(boss, branch)
    suv, far = add(boss, branch, vehicleClass="SUV"), add(boss, elsewhere)
    r = me(CREATE_CLASS, {"l": branch, "c": "MIDSIZE", **days(0, 3)})["createClassReservation"]
    n = r["confirmationCode"]
    me(CREATE, {"v": busy, **days(2, 5)})
    boss(RETIRE, {"id": retired})
    for wrong in (retired, suv, far, "999999999", "abc", ""):
        assert counter.error_code(PICK_UP, {"n": n, "v": wrong}) == "INVALID_SWAP", wrong
    assert counter.error_code(PICK_UP, {"n": n, "v": busy}) == "VEHICLE_UNAVAILABLE"
    assert me(MINE, {"n": n})["reservation"] == r
    assert not is_free(me, v, days(0, 3)) and all(is_free(me, x, days(0, 2)) for x in (busy, suv, far))
    assert me.error_code(PICK_UP, {"n": n, "v": suv}) == "FORBIDDEN"
    assert counter(PICK_UP, {"n": n, "v": v})["pickUp"]["vehicle"] == {"id": v}, "its own vehicle is no swap"
    assert counter.error_code(PICK_UP, {"n": n, "v": suv}) == "INVALID_TRANSITION", "the status comes first"


def test_a_vehicle_the_customer_chose_is_not_swapped(boss, counter, me, branch):
    v, w = add(boss, branch), add(boss, branch)
    n = me(CREATE, {"v": v, **days(0, 3)})["createReservation"]["confirmationCode"]
    assert counter.error_code(PICK_UP, {"n": n, "v": w}) == "INVALID_SWAP"
    assert is_free(me, w, days(0, 3))
    assert counter(PICK_UP, {"n": n, "v": v})["pickUp"]["status"] == "ACTIVE"


def test_two_staff_swap_to_the_same_vehicle_and_one_gets_it(boss, counter, me, branch):
    ids = [add(boss, branch) for _ in range(3)]
    codes = [me(CREATE_CLASS, {"l": branch, "c": "MIDSIZE", **days(0, 3)})["createClassReservation"]["confirmationCode"] for _ in range(2)]
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(lambda n: counter.raw(PICK_UP, {"n": n, "v": ids[2]}), codes))
    assert [a["errors"][0]["extensions"]["code"] for a in answers if a.get("errors")] == ["VEHICLE_UNAVAILABLE"], answers
    held = [x for x in ids if not is_free(me, x, days(0, 3))]
    now = sorted(me(MINE, {"n": n})["reservation"]["vehicle"]["id"] for n in codes)
    assert sorted(held) == now and ids[2] in now


# --- a vehicle that is not back yet (user, 2026-12-15: card "previous rental not returned" = A) ------------

def test_a_vehicle_that_is_not_returned_is_not_handed_over_again(boss, counter, me, branch):
    v = add(boss, branch)
    late, following = (me(CREATE, {"v": v, **days(n, n + 1)})["createReservation"] for n in (0, 1))
    counter(PICK_UP, {"n": late["confirmationCode"]})
    assert counter.error_code(PICK_UP, {"n": following["confirmationCode"]}) == "VEHICLE_NOT_RETURNED"
    assert counter.error_code(PICK_UP, {"n": following["confirmationCode"], "v": v}) == "VEHICLE_NOT_RETURNED"
    assert me(MINE, {"n": following["confirmationCode"]})["reservation"] == following
    counter(RETURN, {"n": late["confirmationCode"]})
    assert counter(PICK_UP, {"n": following["confirmationCode"]})["pickUp"]["status"] == "ACTIVE"


def test_a_class_reservation_gets_another_vehicle_when_its_own_is_not_back(boss, counter, me, branch):
    v, w, x = (add(boss, branch) for _ in range(3))
    late = me(CREATE, {"v": v, **days(0, 1)})["createReservation"]
    late_too = me(CREATE, {"v": w, **days(0, 1)})["createReservation"]
    r = me(CREATE_CLASS, {"l": branch, "c": "MIDSIZE", **days(1, 3)})["createClassReservation"]
    assert r["vehicle"] == {"id": v}
    for out in (late, late_too):
        counter(PICK_UP, {"n": out["confirmationCode"]})
    n = r["confirmationCode"]
    assert counter.error_code(PICK_UP, {"n": n}) == "VEHICLE_NOT_RETURNED"
    assert counter.error_code(PICK_UP, {"n": n, "v": w}) == "VEHICLE_NOT_RETURNED", "free by its holds, but not back"
    assert me(MINE, {"n": n})["reservation"] == r
    assert is_free(me, w, days(1, 3)) and not is_free(me, v, days(1, 3)), "a swap that fails moves no hold"
    assert counter(PICK_UP, {"n": n, "v": x})["pickUp"]["vehicle"] == {"id": x}


def test_two_reservations_of_one_vehicle_handed_over_at_the_same_time_one_wins(boss, counter, me, branch):
    for _ in range(5):
        v = add(boss, branch)
        codes = [me(CREATE, {"v": v, **days(n, n + 1)})["createReservation"]["confirmationCode"] for n in range(4)]
        with ThreadPoolExecutor(4) as pool:
            answers = list(pool.map(lambda n: counter.raw(PICK_UP, {"n": n}), codes))
        assert [a["errors"][0]["extensions"]["code"] for a in answers if a.get("errors")] == ["VEHICLE_NOT_RETURNED"] * 3, answers
