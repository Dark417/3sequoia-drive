"""P1 exit criteria for booking (Requirements F1.4, F2.1 to F2.4, F4.1, F4.2, N2, N3; Design Doc section 4).

Black box. Business calls go through the gateway (`gw`), as ui-web does. Every test books its own
random far-future window, so tests do not collide with each other or with data left by earlier runs.
"""
import math
import random
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from graphql import GraphQLEnumType, GraphQLObjectType, build_schema

from conftest import BOOKING, GATEWAY, REPO

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
CODE = re.compile(r"^SQ-[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}$")
ISO_Z = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

RESERVATION_FIELDS = """
  id confirmationCode status pickupAt returnAt days dailyRateCents subtotalCents taxCents totalCents createdAt
  vehicle { id }
"""
QUOTE = """query($v: ID!, $p: DateTime!, $r: DateTime!) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r) {
  days dailyRateCents subtotalCents taxCents totalCents pickupAt returnAt vehicle { id } } }"""
CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) {" + RESERVATION_FIELDS + "} }"
CANCEL = "mutation($c: String!) { cancelReservation(confirmationCode: $c) {" + RESERVATION_FIELDS + "} }"
AVAILABLE = "query($p: DateTime, $r: DateTime, $l: ID) { vehicles(pickupAt: $p, returnAt: $r, locationId: $l) { id location { id } } }"


def z(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def window(days: float = 3) -> tuple[datetime, datetime]:
    """A random window between 2035 and 2085, on a whole hour."""
    start = datetime(2035, 1, 1, tzinfo=timezone.utc) + random.randrange(50 * 365 * 24) * HOUR
    return start, start + days * DAY


def args(vehicle_id: str, start: datetime, end: datetime) -> dict:
    return {"v": vehicle_id, "p": z(start), "r": z(end)}


def expected_price(rate: int, start: datetime, end: datetime) -> dict:
    days = max(1, math.ceil((end - start) / DAY))
    subtotal = days * rate
    tax = (subtotal * 825 + 5000) // 10000
    return {"days": days, "dailyRateCents": rate, "subtotalCents": subtotal, "taxCents": tax, "totalCents": subtotal + tax}


@pytest.fixture(scope="module")
def vehicles(gw) -> list[dict]:
    return gw("{ vehicles { id dailyRateCents location { id } } }")["vehicles"]


def available_ids(gw, start: datetime, end: datetime, location_id: str | None = None) -> set[str]:
    return {v["id"] for v in gw(AVAILABLE, {"p": z(start), "r": z(end), "l": location_id})["vehicles"]}


# --- service rules -------------------------------------------------------------------------

def test_healthz():
    for base in (BOOKING, GATEWAY):
        assert httpx.get(f"{base}/healthz", timeout=5).status_code == 200, base


def test_no_rest_business_endpoints():
    for base in (BOOKING, GATEWAY):
        for path in ("/reservations", "/quote", "/api/reservations", "/vehicles"):
            assert httpx.get(f"{base}{path}", timeout=5).status_code == 404, base + path


def test_booking_is_a_federation_subgraph(booking):
    sdl = booking("{ _service { sdl } }")["_service"]["sdl"]
    assert "@key" in sdl and "Reservation" in sdl and "Vehicle" in sdl


def _type_ref(t: dict) -> str:
    if t["kind"] == "NON_NULL":
        return _type_ref(t["ofType"]) + "!"
    if t["kind"] == "LIST":
        return "[" + _type_ref(t["ofType"]) + "]"
    return t["name"]


TYPE_QUERY = """
query($n: String!) { __type(name: $n) {
  enumValues { name }
  fields { name
    args { name type { ...T } }
    type { ...T } } } }
fragment T on __Type { kind name ofType { kind name ofType { kind name ofType { kind name } } } }
"""


def test_booking_schema_matches_contract(booking):
    sdl = (REPO / "contracts/graphql/booking.graphqls").read_text()
    sdl = sdl[sdl.index("scalar DateTime"):]  # drop the comments and the federation @link header
    contract = build_schema(re.sub(r"@key\([^)]*\)", "", sdl))
    for name, t in contract.type_map.items():
        if name.startswith("__") or not isinstance(t, (GraphQLObjectType, GraphQLEnumType)):
            continue
        served = booking(TYPE_QUERY, {"n": name})["__type"]
        assert served is not None, f"type {name} is missing"
        if isinstance(t, GraphQLEnumType):
            assert {v["name"] for v in served["enumValues"]} == set(t.values), name
            continue
        got = {f["name"]: f for f in served["fields"] if not f["name"].startswith("_")}
        assert set(got) == set(t.fields), f"fields of {name}"
        for fname, f in t.fields.items():
            assert _type_ref(got[fname]["type"]) == str(f.type), f"{name}.{fname}"
            got_args = {a["name"]: _type_ref(a["type"]) for a in got[fname]["args"]}
            assert got_args == {a: str(arg.type) for a, arg in f.args.items()}, f"args of {name}.{fname}"


def test_one_query_spans_both_subgraphs(gw, vehicles):
    v = vehicles[0]
    start, end = window()
    code = gw(CREATE, args(v["id"], start, end))["createReservation"]["confirmationCode"]
    data = gw(
        "query($c: String!) { reservation(confirmationCode: $c) { confirmationCode vehicle { make model location { code } } } locations { code } }",
        {"c": code},
    )
    assert data["reservation"]["vehicle"]["make"] and data["reservation"]["vehicle"]["location"]["code"]
    assert len(data["locations"]) >= 4


# --- F2.1: quote (invariant I4, N3) --------------------------------------------------------

@pytest.mark.parametrize("length", [HOUR, DAY, DAY + timedelta(seconds=1), 49 * HOUR, 3 * DAY, 30 * DAY])
def test_quote_follows_the_formula(gw, vehicles, length):
    v = vehicles[1]
    start, _ = window()
    q = gw(QUOTE, args(v["id"], start, start + length))["quote"]
    assert {k: q[k] for k in ("days", "dailyRateCents", "subtotalCents", "taxCents", "totalCents")} == expected_price(v["dailyRateCents"], start, start + length)
    assert q["vehicle"]["id"] == v["id"]


def test_quote_tax_rounds_half_up(gw, vehicles):
    # subtotal % 400 == 200 makes subtotal * 8.25% end in exactly half a cent.
    cases = [(v, d) for v in vehicles for d in (1, 2, 3, 4) if (v["dailyRateCents"] * d) % 400 == 200]
    assert cases, "the seed should contain at least one half-cent case"
    for v, d in cases:
        start, _ = window()
        q = gw(QUOTE, args(v["id"], start, start + d * DAY))["quote"]
        assert q["taxCents"] * 10000 == q["subtotalCents"] * 825 + 5000, (v["id"], d)


def test_quote_is_repeatable(gw, vehicles):
    a = args(vehicles[2]["id"], *window())
    assert gw(QUOTE, a) == gw(QUOTE, a)


def test_quote_holds_nothing(gw, vehicles):
    v = vehicles[2]
    start, end = window()
    gw(QUOTE, args(v["id"], start, end))
    assert v["id"] in available_ids(gw, start, end)


# --- DateTime scalar -----------------------------------------------------------------------

def test_datetime_output_is_utc_seconds_z(gw, vehicles):
    start, end = window()
    q = gw(QUOTE, {"v": vehicles[0]["id"], "p": start.astimezone(timezone(timedelta(hours=-5))).isoformat(), "r": z(end)})["quote"]
    assert q["pickupAt"] == z(start) and q["returnAt"] == z(end)
    r = gw(CREATE, args(vehicles[0]["id"], start, end))["createReservation"]
    assert r["pickupAt"] == z(start) and ISO_Z.match(r["createdAt"])


def test_datetime_without_offset_is_rejected(gw, vehicles):
    body = gw.raw(QUOTE, {"v": vehicles[0]["id"], "p": "2040-05-01T10:00:00", "r": "2040-05-02T10:00:00"})
    assert body.get("errors") and not (body.get("data") or {}).get("quote")


# --- F2.4: reasons a booking is refused ----------------------------------------------------

@pytest.mark.parametrize("operation", [QUOTE, CREATE])
def test_time_rules(gw, vehicles, operation):
    v = vehicles[3]["id"]
    start, _ = window()
    past = datetime(2020, 1, 1, tzinfo=timezone.utc)
    assert gw.error_code(operation, args(v, start, start)) == "INVALID_DATES"
    assert gw.error_code(operation, args(v, start, start - HOUR)) == "INVALID_DATES"
    assert gw.error_code(operation, args(v, past, past + DAY)) == "PICKUP_IN_PAST"
    assert gw.error_code(operation, args(v, start, start + 30 * DAY + timedelta(seconds=1))) == "RENTAL_TOO_LONG"
    # local checks come before the vehicle lookup
    assert gw.error_code(operation, args("999999", past, past + DAY)) == "PICKUP_IN_PAST"


@pytest.mark.parametrize("operation", [QUOTE, CREATE])
def test_unknown_vehicle(gw, operation):
    start, end = window()
    for bad in ("999999", "abc", ""):
        assert gw.error_code(operation, args(bad, start, end)) == "VEHICLE_NOT_FOUND", bad


def test_refused_booking_holds_nothing(gw, vehicles):
    v = vehicles[3]["id"]
    start, _ = window()
    assert gw.error_code(CREATE, args(v, start, start + 31 * DAY)) == "RENTAL_TOO_LONG"
    assert v in available_ids(gw, start, start + DAY)


# --- F2.2, F4.1: create and list -----------------------------------------------------------

def test_create_reservation(gw, vehicles):
    v = vehicles[4]
    start, end = window(2.5)
    r = gw(CREATE, args(v["id"], start, end))["createReservation"]
    assert r["status"] == "CONFIRMED"
    assert CODE.match(r["confirmationCode"]), r["confirmationCode"]
    assert r["id"] and r["vehicle"]["id"] == v["id"]
    assert (r["pickupAt"], r["returnAt"]) == (z(start), z(end))
    assert {k: r[k] for k in ("days", "dailyRateCents", "subtotalCents", "taxCents", "totalCents")} == expected_price(v["dailyRateCents"], start, end)

    one = gw("query($c: String!) { reservation(confirmationCode: $c) {" + RESERVATION_FIELDS + "} }", {"c": r["confirmationCode"]})["reservation"]
    assert one == r
    mine = gw("{ reservations {" + RESERVATION_FIELDS + "} }")["reservations"]
    assert r in mine
    created = [m["createdAt"] for m in mine]
    assert created == sorted(created, reverse=True), "newest first"
    assert len({m["confirmationCode"] for m in mine}) == len(mine) == len({m["id"] for m in mine})


def test_unknown_confirmation_code(gw):
    assert gw("{ reservation(confirmationCode: \"SQ-NOPE00\") { id } }")["reservation"] is None
    assert gw.error_code(CANCEL, {"c": "SQ-NOPE00"}) == "RESERVATION_NOT_FOUND"


# --- F1.4: availability (invariant I2) -----------------------------------------------------

def test_booked_vehicle_disappears_only_for_overlapping_times(gw, vehicles):
    v = vehicles[5]
    start, end = window(3)
    everything = {x["id"] for x in vehicles}
    assert available_ids(gw, start, end) <= everything
    assert v["id"] in available_ids(gw, start, end)
    gw(CREATE, args(v["id"], start, end))

    overlapping = [(start, end), (start - DAY, start + HOUR), (end - HOUR, end + DAY), (start + HOUR, end - HOUR), (start - DAY, end + DAY)]
    for s, e in overlapping:
        got = available_ids(gw, s, e)
        assert v["id"] not in got, (s, e)
        assert got <= everything
    for s, e in [(end, end + DAY), (start - DAY, start), (end + DAY, end + 2 * DAY)]:  # half-open: back to back is free
        assert v["id"] in available_ids(gw, s, e), (s, e)
    assert v["id"] in {x["id"] for x in gw("{ vehicles { id } }")["vehicles"]}, "without dates the whole fleet is listed"


def test_availability_combines_with_other_filters(gw, vehicles):
    v = vehicles[6]
    start, end = window()
    loc = v["location"]["id"]
    same_location = {x["id"] for x in vehicles if x["location"]["id"] == loc}
    assert available_ids(gw, start, end, loc) == same_location
    gw(CREATE, args(v["id"], start, end))
    assert available_ids(gw, start, end, loc) == same_location - {v["id"]}


def test_availability_needs_both_times_in_order(gw):
    start, end = window()
    assert gw.error_code(AVAILABLE, {"p": z(start), "r": None, "l": None}) == "INVALID_DATES"
    assert gw.error_code(AVAILABLE, {"p": None, "r": z(end), "l": None}) == "INVALID_DATES"
    assert gw.error_code(AVAILABLE, {"p": z(end), "r": z(start), "l": None}) == "INVALID_DATES"
    assert gw.error_code(AVAILABLE, {"p": z(start), "r": z(start), "l": None}) == "INVALID_DATES"


# --- F2.3, N2: no double booking (invariant I3) --------------------------------------------

def test_overlap_is_refused_back_to_back_is_allowed(gw, vehicles):
    v = vehicles[7]["id"]
    start, end = window(2)
    gw(CREATE, args(v, start, end))
    for s, e in [(start, end), (start + HOUR, end + DAY), (start - DAY, start + HOUR), (start + HOUR, end - HOUR)]:
        assert gw.error_code(CREATE, args(v, s, e)) == "VEHICLE_UNAVAILABLE", (s, e)
    assert gw(CREATE, args(v, end, end + DAY))["createReservation"]["status"] == "CONFIRMED"
    assert gw(CREATE, args(v, start - DAY, start))["createReservation"]["status"] == "CONFIRMED"


def _race(gw, requests: list[dict]) -> list[dict]:
    with ThreadPoolExecutor(max_workers=len(requests)) as pool:
        return list(pool.map(lambda a: gw.raw(CREATE, a), requests))


def _exactly_one_wins(results: list[dict]) -> dict:
    won = [r["data"]["createReservation"] for r in results if not r.get("errors")]
    lost = [r["errors"][0]["extensions"]["code"] for r in results if r.get("errors")]
    assert len(won) == 1, f"{len(won)} of {len(results)} concurrent bookings succeeded"
    assert lost == ["VEHICLE_UNAVAILABLE"] * (len(results) - 1)
    return won[0]


def test_twenty_concurrent_bookings_of_the_same_window(gw, vehicles):
    v = vehicles[8]["id"]
    start, end = window(2)
    winner = _exactly_one_wins(_race(gw, [args(v, start, end)] * 20))
    confirmed = [r for r in gw("{ reservations {" + RESERVATION_FIELDS + "} }")["reservations"]
                 if r["vehicle"]["id"] == v and r["pickupAt"] == z(start) and r["status"] == "CONFIRMED"]
    assert confirmed == [winner]


def test_concurrent_bookings_of_staggered_overlapping_windows(gw, vehicles):
    v = vehicles[9]["id"]
    start, _ = window()
    # twelve one-day windows, each starting an hour after the previous one: every pair overlaps
    _exactly_one_wins(_race(gw, [args(v, start + i * HOUR, start + i * HOUR + DAY) for i in range(12)]))


def test_concurrent_bookings_of_different_vehicles_all_succeed(gw, vehicles):
    start, end = window()
    results = _race(gw, [args(v["id"], start, end) for v in vehicles[:10]])
    assert all(not r.get("errors") for r in results), results
    assert len({r["data"]["createReservation"]["confirmationCode"] for r in results}) == 10


# --- F4.2: cancel (invariant I5) -----------------------------------------------------------

def test_cancel_frees_the_vehicle(gw, vehicles):
    v = vehicles[10]["id"]
    start, end = window()
    r = gw(CREATE, args(v, start, end))["createReservation"]
    assert v not in available_ids(gw, start, end)

    c = gw(CANCEL, {"c": r["confirmationCode"]})["cancelReservation"]
    assert c == {**r, "status": "CANCELLED"}
    assert v in available_ids(gw, start, end)
    assert gw.error_code(CANCEL, {"c": r["confirmationCode"]}) == "CANNOT_CANCEL"

    again = gw(CREATE, args(v, start, end))["createReservation"]
    assert again["status"] == "CONFIRMED" and again["confirmationCode"] != r["confirmationCode"]
    mine = {m["confirmationCode"]: m["status"] for m in gw("{ reservations { confirmationCode status } }")["reservations"]}
    assert mine[r["confirmationCode"]] == "CANCELLED" and mine[again["confirmationCode"]] == "CONFIRMED"
