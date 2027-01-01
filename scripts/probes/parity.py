"""Parity probe (P4-F5-T1): the same requests to the Python stack and to the Java stack, answers compared.

    python scripts/probes/parity.py

Starts each stack in turn (dev.start_stack, empty SQLite files in a temp folder, no UI needed but started anyway),
sends one fixed scenario through its edge (finding cars, quotes, booking, cancelling, accounts, every error code,
bad requests; P5: profile, roles, licence, pick-up, return, late fee, no-show; P6: Admin
operations, search filters, class booking, date changes, swap; P7: options, one-way rentals, airport fee, changed prices,
every card, the ledger of each reservation; P9: host vehicles, the calendar, requests, accept, decline, host cancel; P10: reviews from both sides, hiding, ratings, pages, the guest rating, host earnings), and keeps status, content-type, Retry-After and the JSON body of each answer. Values that differ by
nature (user and reservation ids, confirmation codes, createdAt) become placeholders numbered by first appearance,
so a Java id that points at the wrong row still shows. Tokens are opaque (`<token>`): two tokens issued in the same
second may be equal, so their behaviour is checked by the next authenticated request instead. A step whose token is
missing (its register or login failed) is marked not run; the rest is still compared, and the probe fails even if
both stacks skipped the same step. A `set_time` step moves a
time of one reservation into the past in booking's temp file, because no API can book there. Refuses SEQUOIA_REUSE=1: it
must not write into running services' data. Prints every difference; exit 1 if any is not
in ACCEPTED (each with its reason). The check functions are pure, so unit tests can feed them answers.
"""
import json
import os
import pathlib
import re
import secrets
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone

import httpx

REPO = pathlib.Path(__file__).resolve().parents[2]
PORT_BASE = {"python": 9080, "java": 8080}
P, R = "2030-06-01T10:00:00Z", "2030-06-04T10:00:00Z"
PASSWORD = "correct horse battery"
STAFF_EMAIL = "parity.staff@example.com"  # made STAFF by verify.seed_staff before the scenario
ADMIN_EMAIL = "parity.admin@example.com"  # P6: made ADMIN by verify.seed_admin

# Differences that are allowed, by step name, with the reason. Empty: the stacks answer alike.
ACCEPTED: dict[str, str] = {}

VEHICLE = "id make model year vehicleClass seats transmission dailyRateCents location { id code name city state }"
RES = ("id confirmationCode status pickupAt returnAt days dailyRateCents subtotalCents taxCents totalCents createdAt"
       " vehicle { id make } customer { id }")
AUTH = "token user { id email }"


def gql(query: str, variables: dict | None = None, token: str | None = None) -> dict:
    return {"method": "POST", "path": "/graphql", "json": {"query": query, "variables": variables or {}}, "token": token}


def scenario() -> list[tuple[str, dict]]:
    """(name, request); `token` is a name ("a", "b") resolved from earlier register answers."""
    reg = "mutation($e: String!, $p: String!) { register(email: $e, password: $p) { " + AUTH + " } }"
    login = "mutation($e: String!, $p: String!) { login(email: $e, password: $p) { " + AUTH + " } }"
    quote = ("query($v: ID!, $p: DateTime!, $r: DateTime!) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r)"
             " { days dailyRateCents subtotalCents taxCents totalCents pickupAt returnAt vehicle { id model } } }")
    create = ("mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p,"
              " returnAt: $r) { " + RES + " } }")
    one = "query($c: String!) { reservation(confirmationCode: $c) { " + RES + " } }"
    cancel = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { id status } }"
    vehicles = "query($l: ID, $c: VehicleClass, $p: DateTime, $r: DateTime) { vehicles(locationId: $l, vehicleClass: $c, pickupAt: $p, returnAt: $r) { id } }"
    steps = [
        ("healthz", {"method": "GET", "path": "/healthz"}),
        ("locations", gql("{ locations { id code name city state } }")),
        ("vehicles all", gql("{ vehicles { " + VEHICLE + " } }")),
        ("vehicles by class", gql(vehicles, {"c": "SUV"})),
        ("vehicles by location", gql(vehicles, {"l": "1"})),
        ("vehicles free in a range", gql(vehicles, {"p": P, "r": R})),
        ("vehicles pickup only", gql(vehicles, {"p": P})),
        ("vehicles return before pickup", gql(vehicles, {"p": R, "r": P})),
        ("vehicles no offset", gql(vehicles, {"p": "2030-06-01T10:00:00", "r": R})),
        ("vehicles lowercase z", gql(vehicles, {"p": "2030-06-01T10:00:00z", "r": R})),
        ("vehicles offset 18:01", gql(vehicles, {"p": "2030-06-01T10:00:00+18:01", "r": R})),
        ("vehicles fraction and offset", gql(vehicles, {"p": "2030-06-01T10:00:00.123456789+05:30", "r": R})),
        ("vehicles bad class", gql(vehicles, {"c": "SPACESHIP"})),
        ("vehicle 1", gql("{ vehicle(id: \"1\") { " + VEHICLE + " } }")),
        ("vehicle unknown", gql("{ vehicle(id: \"99999\") { id } }")),
        ("vehicle not canonical", gql("{ vehicle(id: \"01\") { id } }")),
        ("quote", gql(quote, {"v": "1", "p": P, "r": R})),
        ("quote fraction cut", gql(quote, {"v": "1", "p": "2030-06-01T10:00:00.9Z", "r": R})),
        ("quote 25 hours", gql(quote, {"v": "2", "p": P, "r": "2030-06-02T11:00:00Z"})),
        ("quote unknown vehicle", gql(quote, {"v": "99999", "p": P, "r": R})),
        ("quote in the past", gql(quote, {"v": "1", "p": "2020-01-01T00:00:00Z", "r": "2020-01-02T00:00:00Z"})),
        ("quote return before pickup", gql(quote, {"v": "1", "p": R, "r": P})),
        ("quote over 30 days", gql(quote, {"v": "1", "p": P, "r": "2030-07-02T10:00:01Z"})),
        ("register a", gql(reg, {"e": "  Parity.A@Example.COM ", "p": PASSWORD})),
        ("register b", gql(reg, {"e": "parity.b@example.com", "p": PASSWORD})),
        ("register taken", gql(reg, {"e": "PARITY.A@example.com", "p": PASSWORD})),
        ("register invalid email", gql(reg, {"e": "a..b@example.com", "p": "short"})),
        ("register weak password", gql(reg, {"e": "parity.c@example.com", "p": "seven77"})),
        ("register long password", gql(reg, {"e": "parity.c@example.com", "p": "x" * 129})),
        ("login wrong password", gql(login, {"e": "parity.a@example.com", "p": "wrong password"})),
        ("login unknown", gql(login, {"e": "nobody@example.com", "p": PASSWORD})),
        ("login invalid email", gql(login, {"e": "nope", "p": PASSWORD})),
        ("login", {**gql(login, {"e": "PARITY.A@EXAMPLE.COM", "p": PASSWORD}), "save_token": "login"}),
        ("me a", gql("{ me { id email } }", token="a")),
        ("me with the login token", gql("{ me { id email } }", token="login")),
        ("me nobody", gql("{ me { id email } }")),
        ("me bad token", {**gql("{ me { id } }"), "raw_auth": "Bearer not.a.token"}),
        ("me wrong scheme", {**gql("{ me { id } }"), "raw_auth": "Basic abc"}),
        ("reservations nobody", gql("{ reservations { id } }")),
        ("create nobody", gql(create, {"v": "1", "p": P, "r": R})),
        ("create a", {**gql(create, {"v": "1", "p": P, "r": R}, "a"), "save": "code1"}),
        ("create overlap", gql(create, {"v": "1", "p": "2030-06-03T10:00:00Z", "r": "2030-06-05T10:00:00Z"}, "b")),
        ("create back to back", gql(create, {"v": "1", "p": R, "r": "2030-06-05T10:00:00Z"}, "b")),
        ("create unknown vehicle", gql(create, {"v": "99999", "p": P, "r": R}, "a")),
        ("create in the past", gql(create, {"v": "1", "p": "2020-01-01T00:00:00Z", "r": "2020-01-02T00:00:00Z"}, "a")),
        ("vehicles free after booking", gql(vehicles, {"p": P, "r": R})),
        ("reservations a", gql("{ reservations { " + RES + " } }", token="a")),
        ("reservation a", gql(one, {"c": "@code1"}, "a")),
        ("reservation as b", gql(one, {"c": "@code1"}, "b")),
        ("reservation unknown", gql(one, {"c": "SQ-ZZZZZZ"}, "a")),
        ("cancel as b", gql(cancel, {"c": "@code1"}, "b")),
        ("cancel a", gql(cancel, {"c": "@code1"}, "a")),
        ("cancel again", gql(cancel, {"c": "@code1"}, "a")),
        ("cancel unknown", gql(cancel, {"c": "SQ-ZZZZZZ"}, "a")),
        ("vehicles free after cancel", gql(vehicles, {"p": P, "r": R})),
        ("entities", gql("query($r: [_Any!]!) { _entities(representations: $r) { __typename } }",
                         {"r": [{"__typename": "Vehicle", "id": "1"}]})),
        ("syntax error", gql("{ vehicles { id }")),
        ("unknown field", gql("{ vehicles { colour } }")),
        ("missing variable", gql("query($v: ID!) { vehicle(id: $v) { id } }")),
        ("wrong variable type", gql("query($v: ID!) { vehicle(id: $v) { id } }", {"v": {"x": 1}})),
        ("no query", {"method": "POST", "path": "/graphql", "json": {"variables": {}}}),
        ("body not json", {"method": "POST", "path": "/graphql", "content": b"{not json", "type": "application/json"}),
        ("body is a list", {"method": "POST", "path": "/graphql", "json": [1, 2]}),
        ("text/plain body", {"method": "POST", "path": "/graphql", "content": b'{"query": "{ locations { id } }"}', "type": "text/plain"}),
        ("GET graphql", {"method": "GET", "path": "/graphql?query=%7B%20locations%20%7B%20id%20%7D%20%7D"}),
        ("unknown path", {"method": "GET", "path": "/nope"}),
        ("POST healthz", {"method": "POST", "path": "/healthz"}),
    ]
    steps += counter_steps(login, create, vehicles)
    steps += fleet_steps(login, create)
    steps += payment_steps()
    steps += host_steps()
    steps += review_steps()
    steps += [(f"login limit {i + 1}", gql(login, {"e": "parity.b@example.com", "p": "wrong " + str(i)})) for i in range(10)]
    steps.append(("login limit 11 right password", gql(login, {"e": "parity.b@example.com", "p": PASSWORD})))
    return steps


def counter_steps(login: str, create: str, vehicles: str) -> list[tuple[str, dict]]:
    """P5. `save` keeps the confirmation code of a booking as @code<n>; "staff" is the token of STAFF_EMAIL."""
    profile = "profile { fullName phone licenseNumber licenseExpiresOn }"
    update = "mutation($i: ProfileInput!) { updateProfile(input: $i) { id email " + profile + " } }"
    counter = RES + " pickedUpAt returnedAt odometerOut odometerIn fuelOut fuelIn lateFeeCents finalTotalCents"
    pick_up = "mutation($c: String!, $o: Int!, $f: Int!) { pickUp(confirmationCode: $c, odometer: $o, fuel: $f) { " + counter + " } }"
    give_back = pick_up.replace("pickUp(", "returnVehicle(")
    fee = "mutation($c: String!) { returnVehicle(confirmationCode: $c, odometer: 5, fuel: 1) { status lateFeeCents finalTotalCents } }"
    find = "query($c: String, $e: String) { staffReservations(confirmationCode: $c, email: $e) { " + counter + " customer { email " + profile + " } } }"
    state = "query($c: String!) { reservation(confirmationCode: $c) { status lateFeeCents finalTotalCents } }"
    jane = {"fullName": " Jane Roe ", "phone": "+1 214 555 0100", "licenseNumber": "TX-1", "licenseExpiresOn": "2030-05-31"}

    def at(code: str, odometer: int = 100, fuel: int = 8) -> dict:
        return {"c": code, "o": odometer, "f": fuel}

    steps = [
        ("login staff", {**gql(login, {"e": STAFF_EMAIL, "p": PASSWORD}), "save_token": "staff"}),
        ("role customer", gql("{ me { role } }", token="a")),
        ("role staff", gql("{ me { role } }", token="staff")),
        ("profile before", gql("{ me { id " + profile + " } }", token="a")),
        ("profile nobody", gql(update, {"i": jane})),
        ("profile save", gql(update, {"i": jane}, "a")),
        ("profile after", gql("{ me { id " + profile + " } }", token="a")),
        ("profile limits", gql(update, {"i": {"fullName": "\U0001f600" * 100, "phone": "5" * 32, "licenseNumber": "\u00a0"}}, "b")),
        ("profile missing phone", gql(update, {"i": {"fullName": "x"}}, "b")),
        ("profile lone surrogate", {"method": "POST", "path": "/graphql", "token": "b", "type": "application/json",
                                    "content": json.dumps({"query": update, "variables": {"i": {"fullName": "a\ud800", "phone": "1"}}}).encode()}),
    ]
    quote = "query($v: ID!, $p: DateTime!, $r: DateTime!) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r) { days } }"
    one = "query($c: String!) { reservation(confirmationCode: $c) { id } }"
    cancel = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { id } }"
    for name, q, v, who in (
            ("quote", quote, {"v": "1'\ud800", "p": P, "r": R}, None), ("book", create, {"v": "1\ud800", "p": P, "r": R}, "b"),
            ("reservation", one, {"c": "SQ-'\ud800"}, "a"), ("cancel", cancel, {"c": "SQ-\ud800"}, "a"),
            ("find", find, {"c": "SQ-'\ud800"}, "staff"), ("pick up", pick_up, at("SQ-\ud800"), "staff"),
            ("return", give_back, at("SQ-'\ud800"), "staff")):
        steps.append((f"{name} lone surrogate", {"method": "POST", "path": "/graphql", "token": who, "type": "application/json",
                                                 "content": json.dumps({"query": q, "variables": v}).encode()}))
    for name, bad in (("blank name", {"fullName": "  "}), ("name too long", {"fullName": "x" * 101}), ("control character", {"phone": "1\t2"}),
                      ("c1 control", {"fullName": "a\u0085b"}), ("empty licence", {"licenseNumber": ""}), ("empty date", {"licenseExpiresOn": ""}),
                      ("no such date", {"licenseExpiresOn": "2031-02-29"}), ("short date", {"licenseExpiresOn": "20310201"}),
                      ("year 0", {"licenseExpiresOn": "0000-01-01"}), ("date too old", {"licenseExpiresOn": "1899-12-31"})):
        steps.append((f"profile {name}", gql(update, {"i": {**jane, **bad}}, "a")))
    steps += [
        ("licence expired", gql(create, {"v": "3", "p": P, "r": R}, "a")),
        ("licence expired, times first", gql(create, {"v": "3", "p": R, "r": P}, "a")),
        ("licence expired, before the vehicle", gql(create, {"v": "99999", "p": P, "r": R}, "a")),
        ("licence valid on the day", gql(update, {"i": {**jane, "licenseExpiresOn": P[:10]}}, "a")),
        ("book c2", {**gql(create, {"v": "3", "p": P, "r": R}, "a"), "save": "code2"}),
        ("book c3", {**gql(create, {"v": "4", "p": P, "r": R}, "a"), "save": "code3"}),
        ("book c4", {**gql(create, {"v": "5", "p": P, "r": R}, "a"), "save": "code4"}),
    ]
    for who in (None, "a"):
        steps += [(f"{name} as {who or 'nobody'}", gql(q, v, who)) for name, q, v in (
            ("find", find, {}), ("pick up", pick_up, at("@code2", -1)), ("return", give_back, at("@code2")), ("no-shows", "mutation { markNoShows }", {}))]
    steps += [
        ("find by code", gql(find, {"c": "@code2"}, "staff")),
        ("find by email", gql(find, {"e": "  PARITY.A@example.com "}, "staff")),
        ("find unknown code", gql(find, {"c": "SQ-ZZZZZZ"}, "staff")),
        ("find unknown email", gql(find, {"e": "nobody@example.com"}, "staff")),
        ("find bad email", gql(find, {"e": "nope"}, "staff")),
        ("find neither", gql(find, {}, "staff")),
        ("find both", gql(find, {"c": "@code2", "e": "parity.a@example.com"}, "staff")),
        ("return before pick up", gql(give_back, at("@code2"), "staff")),
        ("pick up fuel 9", gql(pick_up, at("@code2", 1, 9), "staff")),
        ("pick up odometer -1", gql(pick_up, at("@code2", -1), "staff")),
        ("pick up odometer too big for Int", gql(pick_up, at("@code2", 2**31), "staff")),
        ("pick up unknown", gql(pick_up, at("SQ-ZZZZZZ"), "staff")),
        ("pick up", gql(pick_up, at("@code2"), "staff")),
        ("pick up again", gql(pick_up, at("@code2"), "staff")),
        ("cancel an active one", gql("mutation($c: String!) { cancelReservation(confirmationCode: $c) { id } }", {"c": "@code2"}, "a")),
        ("return lower odometer", gql(give_back, at("@code2", 99), "staff")),
        ("return unknown", gql(give_back, at("SQ-ZZZZZZ"), "staff")),
        ("return", gql(give_back, at("@code2", 100, 0), "staff")),
        ("return again", gql(give_back, at("@code2", 99), "staff")),
        ("pick up c3", gql("mutation($c: String!) { pickUp(confirmationCode: $c, odometer: 0, fuel: 0) { status } }", {"c": "@code3"}, "staff")),
        ("c3 was due 26.5 hours ago", {"set_time": ("code3", "return_at", timedelta(hours=26, minutes=30))}),
        ("late return", gql(fee, {"c": "@code3"}, "staff")),
        ("c4 was due for pick-up 25 hours ago", {"set_time": ("code4", "pickup_at", timedelta(hours=25))}),
        ("mark no-shows", gql("mutation { markNoShows }", token="staff")),
        ("mark no-shows again", gql("mutation { markNoShows }", token="staff")),
        ("no-show state", gql(state, {"c": "@code4"}, "a")),
        ("pick up a no-show", gql(pick_up, at("@code4"), "staff")),
        ("vehicles free after a no-show", gql(vehicles, {"p": P, "r": R})),
    ]
    return steps


def fleet_steps(login: str, create: str) -> list[tuple[str, dict]]:
    """P6, on a location of its own (5) with vehicles 21 to 24. "admin" is the token of ADMIN_EMAIL; b books (a has a licence date)."""
    vehicle = VEHICLE + " ownDailyRateCents retiredAt"
    place = "id code name city state openingHours"
    money = "days dailyRateCents subtotalCents taxCents totalCents"
    held = RES + " bookedClass"
    add_vehicle = "mutation($i: VehicleInput!) { addVehicle(input: $i) { " + vehicle + " } }"
    update_vehicle = "mutation($id: ID!, $i: VehicleInput!) { updateVehicle(id: $id, input: $i) { " + vehicle + " } }"
    retire = "mutation($id: ID!) { retireVehicle(id: $id) { " + vehicle + " } }"
    restore = "mutation($id: ID!) { restoreVehicle(id: $id) { " + vehicle + " } }"
    add_place = "mutation($i: LocationInput!) { addLocation(input: $i) { " + place + " } }"
    update_place = "mutation($id: ID!, $i: LocationInput!) { updateLocation(id: $id, input: $i) { " + place + " } }"
    set_rate = "mutation($l: ID!, $c: VehicleClass!, $r: Int!) { setClassRate(locationId: $l, vehicleClass: $c, dailyRateCents: $r) { location { code } vehicleClass dailyRateCents } }"
    clear_rate = "mutation($l: ID!, $c: VehicleClass!) { clearClassRate(locationId: $l, vehicleClass: $c) }"
    out = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { addMaintenance(vehicleId: $v, startAt: $p, endAt: $r) { startAt endAt vehicle { id make } } }"
    end = "mutation($id: ID!) { endMaintenance(id: $id) }"
    search = """query($l: ID, $s: Int, $t: Transmission, $o: VehicleSort, $p: DateTime, $r: DateTime) {
      vehicles(locationId: $l, minSeats: $s, transmission: $t, sort: $o, pickupAt: $p, returnAt: $r) { id dailyRateCents } }"""
    offers = "query($l: ID!, $p: DateTime!, $r: DateTime!) { classOffers(locationId: $l, pickupAt: $p, returnAt: $r) { vehicleClass dailyRateCents location { code } example { id } } }"
    by_class = "(locationId: $l, vehicleClass: $c, pickupAt: $p, returnAt: $r)"
    quote_class = "query($l: ID!, $c: VehicleClass!, $p: DateTime!, $r: DateTime!) { quoteClass" + by_class + " { pickupAt returnAt vehicle { id } " + money + " } }"
    book_class = "mutation($l: ID!, $c: VehicleClass!, $p: DateTime!, $r: DateTime!) { createClassReservation" + by_class + " { " + held + " } }"
    change = "mutation($c: String!, $p: DateTime!, $r: DateTime!) { changeReservationDates(confirmationCode: $c, pickupAt: $p, returnAt: $r) { " + held + " } }"
    quote_change = "query($c: String!, $p: DateTime!, $r: DateTime!) { quoteChange(confirmationCode: $c, pickupAt: $p, returnAt: $r) { pickupAt returnAt vehicle { id } " + money + " } }"
    swap = "mutation($c: String!, $v: ID) { pickUp(confirmationCode: $c, odometer: 1, fuel: 8, vehicleId: $v) { " + held + " } }"
    cancel = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { id status } }"

    def days(first: int, last: int) -> dict:
        return {"p": f"2031-03-{first:02}T10:00:00Z", "r": f"2031-03-{last:02}T10:00:00Z"}

    waco = {"code": "ACT", "name": " Waco ", "city": "Waco", "state": "TX", "openingHours": "Mon-Fri 08:00-18:00"}
    car = {"make": " Toyota ", "model": "Camry", "year": 2025, "vehicleClass": "MIDSIZE", "seats": 5, "transmission": "AUTOMATIC",
           "dailyRateCents": 5000, "locationId": "5"}
    midsize = {"l": "5", "c": "MIDSIZE"}
    steps = [("login admin", {**gql(login, {"e": ADMIN_EMAIL, "p": PASSWORD}), "save_token": "admin"}), ("role admin", gql("{ me { role } }", token="admin"))]
    for who in (None, "b", "staff"):
        steps += [(f"{name} as {who or 'nobody'}", gql(q, v, who)) for name, q, v in (
            ("add vehicle", add_vehicle, {"i": {**car, "seats": 0}}), ("retire", retire, {"id": "1"}), ("add location", add_place, {"i": waco}),
            ("set rate", set_rate, {"l": "1", "c": "SUV", "r": 1}), ("maintenance", out, {"v": "1", **days(1, 2)}), ("admin vehicles", "{ adminVehicles { id } }", {}))]
    steps += [("add location", gql(add_place, {"i": waco}, "admin")), ("add location, code taken", gql(add_place, {"i": waco}, "admin"))]
    for name, bad in (("short code", {"code": "A"}), ("small letters", {"code": "act"}), ("code not ASCII", {"code": "ÄBC"}), ("blank name", {"name": "  "}),
                      ("long city", {"city": "x" * 101}), ("state", {"state": "Tx"}), ("empty hours", {"openingHours": ""}), ("hours with a line end", {"openingHours": "a\nb"})):
        steps.append((f"add location, {name}", gql(add_place, {"i": {**waco, **bad}}, "admin")))
    steps += [
        ("update location", gql(update_place, {"id": "5", "i": {"code": "ACT", "name": "Waco North", "city": "Waco", "state": "TX"}}, "admin")),
        ("update location, code taken", gql(update_place, {"id": "5", "i": {**waco, "code": "DFW"}}, "admin")),
        ("update location unknown", gql(update_place, {"id": "99", "i": waco}, "admin")),
        ("locations p6", gql("{ locations { " + place + " } }")),
        ("add vehicle 21", gql(add_vehicle, {"i": car}, "admin")),
        ("add vehicle 22", gql(add_vehicle, {"i": {**car, "dailyRateCents": 4500, "seats": 4, "transmission": "MANUAL"}}, "admin")),
        ("add vehicle 23", gql(add_vehicle, {"i": {**car, "vehicleClass": "SUV", "seats": 7, "dailyRateCents": 8000}}, "admin")),
        ("add vehicle 24", gql(add_vehicle, {"i": {**car, "model": "🚗" * 50}}, "admin")),
    ]
    for name, bad in (("blank make", {"make": " "}), ("long model", {"model": "x" * 51}), ("year", {"year": 1989}), ("seats", {"seats": 16}), ("rate", {"dailyRateCents": 99}),
                      ("unknown location", {"locationId": "99"}), ("location not an id", {"locationId": "05"})):
        steps += [(f"add vehicle, {name}", gql(add_vehicle, {"i": {**car, **bad}}, "admin")), (f"update vehicle, {name}", gql(update_vehicle, {"id": "21", "i": {**car, **bad}}, "admin"))]
    steps += [
        ("update vehicle unknown", gql(update_vehicle, {"id": "99", "i": car}, "admin")),
        ("search price up", gql(search, {"l": "5", "o": "PRICE_ASC"})), ("search price down", gql(search, {"l": "5", "o": "PRICE_DESC"})),
        ("search seats", gql(search, {"s": 7})), ("search manual", gql(search, {"t": "MANUAL"})), ("search bad sort", gql(search, {"o": "BEST"})),
        ("offers", gql(offers, {"l": "5", **days(1, 3)})), ("offers nowhere", gql(offers, {"l": "99", **days(1, 3)})), ("offers bad dates", gql(offers, {"l": "5", **days(3, 1)})),
        ("set rate", gql(set_rate, {**midsize, "r": 6000}, "admin")), ("set rate too low", gql(set_rate, {**midsize, "r": 99}, "admin")),
        ("set rate nowhere", gql(set_rate, {"l": "99", "c": "SUV", "r": 6000}, "admin")),
        ("rates", gql("{ classRates { location { code } vehicleClass dailyRateCents } }", token="admin")),
        ("search with the class rate", gql(search, {"l": "5", "o": "PRICE_ASC"})),
        ("quote class", gql(quote_class, {**midsize, **days(1, 4)})),
        ("clear rate", gql(clear_rate, midsize, "admin")), ("clear rate again", gql(clear_rate, midsize, "admin")), ("clear rate nowhere", gql(clear_rate, {"l": "x", "c": "SUV"}, "admin")),
        ("quote class, lowest own rate", gql(quote_class, {**midsize, **days(1, 4)})),
        ("quote class not here", gql(quote_class, {"l": "5", "c": "TRUCK", **days(1, 4)})), ("quote class nowhere", gql(quote_class, {"l": "x", "c": "SUV", **days(1, 4)})),
        ("quote class bad dates", gql(quote_class, {**midsize, **days(4, 1)})),
        ("book class nobody", gql(book_class, {**midsize, **days(1, 4)})),
        ("book class c5", {**gql(book_class, {**midsize, **days(1, 4)}, "b"), "save": "code5"}),
        ("book vehicle c6", {**gql(create, {"v": "22", **days(5, 8)}, "b"), "save": "code6"}),
        ("book class c7", {**gql(book_class, {**midsize, **days(1, 4)}, "b"), "save": "code7"}),
        ("book class, last one", {**gql(book_class, {**midsize, **days(1, 4)}, "b"), "save": "code8"}),
        ("book class, none left", gql(book_class, {**midsize, **days(2, 3)}, "b")),
        ("book class, expired licence", gql(book_class, {**midsize, **days(1, 4)}, "a")),
        ("maintenance over bookings", gql(out, {"v": "22", **days(1, 9)}, "admin")),
        ("maintenance", gql(out, {"v": "22", **days(10, 12)}, "admin")), ("maintenance twice", gql(out, {"v": "22", **days(11, 13)}, "admin")),
        ("maintenance bad dates", gql(out, {"v": "22", **days(12, 12)}, "admin")), ("maintenance unknown vehicle", gql(out, {"v": "99", **days(1, 2)}, "admin")),
        ("maintenance list", gql("{ maintenance { startAt endAt vehicle { id make } } }", token="admin")), ("end maintenance unknown", gql(end, {"id": "9999"}, "admin")),
        ("update vehicle, has bookings", gql(update_vehicle, {"id": "22", "i": {**car, "vehicleClass": "SUV"}}, "admin")),
        ("update vehicle", gql(update_vehicle, {"id": "22", "i": {**car, "model": "Camry XLE"}}, "admin")),
        ("quote change", gql(quote_change, {"c": "@code6", **days(6, 10)}, "b")), ("quote change as a", gql(quote_change, {"c": "@code6", **days(6, 10)}, "a")),
        ("change into maintenance", gql(change, {"c": "@code6", **days(9, 11)}, "b")), ("change as a", gql(change, {"c": "@code6", **days(6, 10)}, "a")),
        ("change nobody", gql(change, {"c": "@code6", **days(6, 10)})), ("change bad dates", gql(change, {"c": "SQ-ZZZZZZ", **days(3, 2)}, "b")),
        ("change", gql(change, {"c": "@code6", **days(6, 10)}, "b")), ("free after the change", gql(search, {"l": "5", **days(5, 6)})),
        ("change again", gql(change, {"c": "@code6", **days(13, 14)}, "b")), ("cancel after changes", gql(cancel, {"c": "@code6"}, "b")),
        ("change a cancelled one", gql(change, {"c": "@code6", **days(6, 10)}, "b")), ("free after the cancel", gql(search, {"l": "5", **days(5, 9)})),
        ("swap to another class", gql(swap, {"c": "@code5", "v": "23"}, "staff")), ("swap to nothing", gql(swap, {"c": "@code5", "v": "x"}, "staff")),
        ("swap to a taken one", gql(swap, {"c": "@code5", "v": "22"}, "staff")), ("cancel c7", gql(cancel, {"c": "@code7"}, "b")),
        ("swap", gql(swap, {"c": "@code5", "v": "22"}, "staff")), ("swap again", gql(swap, {"c": "@code5", "v": "21"}, "staff")),
        ("free after the swap", gql(search, {"l": "5", **days(1, 4)})),
        ("retire", gql(retire, {"id": "21"}, "admin")), ("retire unknown", gql(retire, {"id": "99"}, "admin")),
        ("book a retired one", gql(create, {"v": "21", **days(20, 21)}, "b")), ("search without it", gql(search, {"l": "5"})),
        ("vehicle retired", gql("{ vehicle(id: \"21\") { " + vehicle + " } }")), ("restore", gql(restore, {"id": "21"}, "admin")),
        ("admin vehicles", gql("{ adminVehicles { " + vehicle + " } }", token="admin")),
        ("reservations b p6", gql("{ reservations { " + held + " } }", token="b")),
    ]
    return steps


def payment_steps() -> list[tuple[str, dict]]:
    """P7, on a location of its own (6, with an airport fee) with vehicles 25 and 26. b books, as in fleet_steps."""
    place = "id code airportFeeCents"
    priced = ("days totalCents taxCents lineItems { kind optionCode quantity amountCents } pickupLocation { id code } dropoffLocation { id code }")
    paid = RES + " bookedClass finalTotalCents paymentPending payments { kind amountCents at } " + priced
    late = "status totalCents lateFeeCents finalTotalCents paymentPending payments { kind amountCents at }"  # not returnAt: set_time moved it
    args = ", $p: DateTime!, $r: DateTime!, $o: [OptionInput!], $d: ID"
    given = ", pickupAt: $p, returnAt: $r, options: $o, dropoffLocationId: $d"
    quote = "query($v: ID!" + args + ") { quote(vehicleId: $v" + given + ") { " + priced + " } }"
    quote_class = "query($l: ID!, $c: VehicleClass!" + args + ") { quoteClass(locationId: $l, vehicleClass: $c" + given + ") { vehicle { id } " + priced + " } }"
    card = args + ", $m: PaymentMethod, $t: Int"
    with_card = given + ", paymentMethod: $m, expectedTotalCents: $t"
    book = "mutation($v: ID!" + card + ") { createReservation(vehicleId: $v" + with_card + ") { " + paid + " } }"
    book_class = "mutation($l: ID!, $c: VehicleClass!" + card + ") { createClassReservation(locationId: $l, vehicleClass: $c" + with_card + ") { " + paid + " } }"
    change = ("mutation($c: String!, $p: DateTime!, $r: DateTime!, $t: Int) { changeReservationDates(confirmationCode: $c, pickupAt: $p, returnAt: $r,"
              " expectedTotalCents: $t) { " + paid + " } }")
    cancel = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { " + paid + " } }"
    pick_up = "mutation($c: String!) { pickUp(confirmationCode: $c, odometer: 1, fuel: 8) { " + paid + " } }"
    give_back = "mutation($c: String!) { returnVehicle(confirmationCode: $c, odometer: 2, fuel: 8) { " + paid + " } }"
    one = "query($c: String!) { reservation(confirmationCode: $c) { " + paid + " } }"
    add_place = "mutation($i: LocationInput!) { addLocation(input: $i) { " + place + " } }"
    add_vehicle = "mutation($i: VehicleInput!) { addVehicle(input: $i) { id location { " + place + " } } }"
    where = "query($id: ID!) { vehicle(id: $id) { location { code } } }"
    search = "query($l: ID, $p: DateTime, $r: DateTime) { vehicles(locationId: $l, pickupAt: $p, returnAt: $r) { id } }"

    def days(first: int, last: int, **more) -> dict:
        return {"p": f"2032-05-{first:02}T10:00:00Z", "r": f"2032-05-{last:02}T10:00:00Z", **more}

    def options(*chosen: tuple[str, int]) -> list[dict]:
        return [{"code": c, "quantity": q} for c, q in chosen]

    tyler = {"code": "TYR", "name": "Tyler", "city": "Tyler", "state": "TX", "airportFeeCents": 1250}
    car = {"make": "Kia", "model": "K5", "year": 2026, "vehicleClass": "FULLSIZE", "seats": 5, "transmission": "AUTOMATIC", "dailyRateCents": 5005, "locationId": "6"}
    by_class = {"l": "6", "c": "FULLSIZE"}
    extras = options(("EXTRA_DRIVER", 3), ("INSURANCE", 1))
    steps = [("rental options", gql("{ rentalOptions { code name dailyPriceCents maxQuantity } }")),
             ("airport fee -1", gql(add_place, {"i": {**tyler, "airportFeeCents": -1}}, "admin")),
             ("airport fee too high", gql(add_place, {"i": {**tyler, "airportFeeCents": 100_001}}, "admin")),
             ("add location 6", gql(add_place, {"i": tyler}, "admin")),
             ("add vehicle 25", gql(add_vehicle, {"i": car}, "admin")), ("add vehicle 26", gql(add_vehicle, {"i": car}, "admin"))]
    steps += [(f"price of {n} days", gql(quote, {"v": "25", **days(1, 1 + n)})) for n in (1, 6, 7, 27, 28, 30)]
    for name, bad in (("unknown", [("GPS", 1)]), ("none of it", [("INSURANCE", 0)]), ("too many", [("CHILD_SEAT", 4)]), ("twice", [("CHILD_SEAT", 1), ("CHILD_SEAT", 1)])):
        steps.append((f"option {name}", gql(quote, {"v": "25", **days(1, 2, o=options(*bad))})))
    steps += [(f"drop-off {d!r}", gql(quote, {"v": "25", **days(1, 2, d=d)})) for d in ("99", "x", "", "06", "6", "1")]
    steps += [
        ("option before drop-off", gql(quote, {"v": "99999", **days(1, 2, d="99", o=options(("GPS", 1)))})), ("vehicle before drop-off", gql(quote, {"v": "99999", **days(1, 2, d="99")})),
        ("class price", gql(quote_class, {**by_class, **days(1, 4, o=extras, d="1")})), ("class drop-off 99", gql(quote_class, {**by_class, **days(1, 4, d="99")})),
        ("card declined", gql(book, {"v": "25", **days(1, 4, m="TEST_DECLINED")}, "b")), ("card without an answer", gql(book, {"v": "25", **days(1, 4, m="TEST_TIMEOUT")}, "b")),
        ("no such card", gql(book, {"v": "25", **days(1, 4, m="VISA")}, "b")), ("free after the cards", gql(search, {"l": "6", **days(1, 4)})),
        ("another price was expected", gql(book, {"v": "25", **days(1, 4, t=1)}, "b")), ("another class price was expected", gql(book_class, {**by_class, **days(1, 4, t=1)}, "b")),
        ("book with everything", {**gql(book, {"v": "25", **days(10, 13, o=extras, d="1")}, "b"), "save": "code9"}),
        ("after a one-way rental", gql(book, {"v": "25", **days(20, 21)}, "b")), ("before a one-way rental", {**gql(book, {"v": "25", **days(8, 10)}, "b"), "save": "code10"}),
        ("class one-way", {**gql(book_class, {**by_class, **days(1, 3, d="1")}, "b"), "save": "code11"}), ("class, none left for one-way", gql(book_class, {**by_class, **days(1, 2, d="1")}, "b")),
        ("new dates, another price", gql(change, {"c": "@code9", **days(11, 15), "t": 5}, "b")), ("new dates with everything", gql(change, {"c": "@code9", **days(11, 15)}, "b")),
        ("cancel gives back", gql(cancel, {"c": "@code10"}, "b")), ("hand over one-way", gql(pick_up, {"c": "@code9"}, "staff")),
        ("where it was", gql(where, {"id": "25"})), ("return one-way", gql(give_back, {"c": "@code9"}, "staff")), ("where it is", gql(where, {"id": "25"})),
        ("free after the move", gql(search, {"l": "1", **days(15, 20)})), ("hand over late", gql(pick_up, {"c": "@code11"}, "staff")),
        ("c11 was due 3.5 hours ago", {"set_time": ("code11", "return_at", timedelta(hours=3, minutes=20))}), ("late return is charged", gql(give_back.replace(paid, late), {"c": "@code11"}, "staff")),
        ("read it again", gql(one, {"c": "@code9"}, "b")),
    ]
    return steps


# P9: the host steps book and block near today (blockDates refuses days before today, and more than 366 days in one call). Fixed once per run, so the two
# stacks get the same days (a run that crosses 00:00 UTC between the stacks can differ).
NOW = datetime.now(timezone.utc).replace(second=0, microsecond=0)
TODAY = NOW.replace(hour=0, minute=0)


def host_steps() -> list[tuple[str, dict]]:
    """P9, on vehicles 27 to 29 that "a" (who has a profile: Jane) lists; b is the guest."""
    vehicle = (" id make model year vehicleClass seats transmission dailyRateCents ownerType instantBook retiredAt blockedDates"
               " owner { id displayName } location { id code name city state airportFeeCents } ")
    put = "mutation($i: HostVehicleInput!) { listMyVehicle(input: $i) {" + vehicle + "} }"
    update = "mutation($v: ID!, $i: HostVehicleInput!) { updateMyVehicle(id: $v, input: $i) {" + vehicle + "} }"
    retire = "mutation($v: ID!) { retireMyVehicle(id: $v) { id retiredAt } }"
    block = "mutation($v: ID!, $d: [String!]!) { blockDates(vehicleId: $v, dates: $d) { id blockedDates } }"
    unblock = block.replace("blockDates(", "unblockDates(")
    mine = "{ myVehicles { id retiredAt } }"
    one = "query($v: ID!) { vehicle(id: $v) {" + vehicle + "} }"
    search = "query($o: OwnerType) { vehicles(ownerType: $o) { id ownerType } }"
    res = (" id confirmationCode status pickupAt returnAt totalCents expiresAt cancelledByHost pickupAddress paymentPending"
           " payments { kind amountCents } host { id displayName } customer { id displayName } lineItems { kind amountCents } ")
    book = ("mutation($v: ID!, $p: DateTime!, $r: DateTime!, $o: [OptionInput!], $d: ID) { createReservation(vehicleId: $v, pickupAt: $p,"
            " returnAt: $r, options: $o, dropoffLocationId: $d) {" + res + "} }")
    quote = "query($v: ID!, $p: DateTime!, $r: DateTime!, $o: [OptionInput!], $d: ID) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r, options: $o, dropoffLocationId: $d) { totalCents } }"
    view = "query($c: String!) { reservation(confirmationCode: $c) {" + res + "} }"
    host_view = "{ hostReservations {" + res + "} }"
    accept = "mutation($c: String!) { acceptReservation(confirmationCode: $c) {" + res + "} }"
    decline = accept.replace("acceptReservation(", "declineReservation(")
    host_cancel = accept.replace("acceptReservation(", "hostCancelReservation(")
    cancel = accept.replace("acceptReservation(", "cancelReservation(")
    pick_up = "mutation($c: String!) { pickUp(confirmationCode: $c, odometer: 1, fuel: 8) { status } }"
    car = {"make": "Honda", "model": "Civic", "year": 2022, "vehicleClass": "COMPACT", "seats": 5, "transmission": "AUTOMATIC",
           "dailyRateCents": 4000, "city": "Plano", "state": "TX", "address": "1200 Main St, Apt 4"}

    def day(n: int) -> str:
        return (TODAY + timedelta(days=n)).strftime("%Y-%m-%d")

    def days(first: int, last: int, **more) -> dict:
        return {"p": f"{day(first)}T10:00:00Z", "r": f"{day(last)}T10:00:00Z", **more}

    soon = {"p": (NOW + timedelta(minutes=90)).strftime("%Y-%m-%dT%H:%M:%SZ"), "r": (NOW + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")}
    return [
        ("host list nobody", gql(put, {"i": car})),
        ("host list without a profile", gql(put, {"i": car}, "admin")),
        ("host list bad year", gql(put, {"i": {**car, "year": 1800}}, "a")),
        ("host list bad state", gql(put, {"i": {**car, "state": "tx"}}, "a")),
        ("host list empty address", gql(put, {"i": {**car, "address": ""}}, "a")),
        ("host list 27", gql(put, {"i": car}, "a")),
        ("host list 28 on request", gql(put, {"i": {**car, "model": "Fit", "instantBook": False}}, "a")),
        ("host list 29", gql(put, {"i": {**car, "city": "Allen"}}, "a")),
        ("my vehicles a", gql(mine, token="a")), ("my vehicles b", gql(mine, token="b")), ("my vehicles nobody", gql(mine)),
        ("no host place in locations", gql("{ locations { id code } }")),
        ("search host vehicles", gql(search, {"o": "HOST"})), ("search company vehicles", gql(search, {"o": "COMPANY"})),
        ("vehicle 27 as the host", gql(one, {"v": "27"}, "a")), ("vehicle 27 as a guest", gql(one, {"v": "27"}, "b")),
        ("vehicle 27 for nobody", gql(one, {"v": "27"})),
        ("update not mine", gql(update, {"v": "27", "i": car}, "b")), ("update a company vehicle", gql(update, {"v": "1", "i": car}, "a")),
        ("update 27", gql(update, {"v": "27", "i": {**car, "model": "Accord", "dailyRateCents": 4500}}, "a")),
        ("retire not mine", gql(retire, {"v": "29"}, "b")), ("retire 29", gql(retire, {"v": "29"}, "a")),
        ("my vehicles after retire", gql(mine, token="a")),
        ("own vehicle quote", gql(quote, {"v": "27", **days(20, 22)}, "a")), ("own vehicle book", gql(book, {"v": "27", **days(20, 22)}, "a")),
        ("host vehicle quote nobody", gql(quote, {"v": "27", **days(20, 22)})),
        ("host vehicle options", gql(quote, {"v": "27", **days(20, 22, o=[{"code": "CHILD_SEAT", "quantity": 1}])}, "b")),
        ("host vehicle one-way", gql(quote, {"v": "27", **days(20, 22, d="1")}, "b")),
        ("book 27 at once", {**gql(book, {"v": "27", **days(20, 22)}, "b"), "save": "code20"}),
        ("update with a booking", gql(update, {"v": "27", "i": {**car, "city": "Frisco"}}, "a")),
        ("block a booked day", gql(block, {"v": "27", "d": [day(30), day(21)]}, "a")),
        ("block days", gql(block, {"v": "27", "d": [day(31), day(30), day(31)]}, "a")),
        ("block not a day", gql(block, {"v": "27", "d": ["2041-13-01"]}, "a")), ("block no day", gql(block, {"v": "27", "d": []}, "a")),
        ("block yesterday", gql(block, {"v": "27", "d": [day(-1)]}, "a")), ("block 400 days ahead", gql(block, {"v": "27", "d": [day(400)]}, "a")),
        ("block 367 days in one call", gql(block, {"v": "27", "d": [day(100 + d) for d in range(367)]}, "a")),
        ("block not mine", gql(block, {"v": "27", "d": [day(32)]}, "b")), ("block nobody", gql(block, {"v": "27", "d": [day(32)]})),
        ("book a blocked day", gql(book, {"v": "27", **days(29, 31)}, "b")),
        ("unblock", gql(unblock, {"v": "27", "d": [day(31), day(35)]}, "a")),
        ("book after unblock", gql(quote, {"v": "27", **days(31, 32)}, "b")),
        ("guest sees the address", gql(view, {"c": "@code20"}, "b")),
        ("guest cannot host cancel", gql(host_cancel, {"c": "@code20"}, "b")),
        ("host cancel", gql(host_cancel, {"c": "@code20"}, "a")), ("host cancel again", gql(host_cancel, {"c": "@code20"}, "a")),
        ("too late to request", gql(book, {"v": "28", **soon}, "b")),
        ("request 28", {**gql(book, {"v": "28", **days(20, 22)}, "b"), "save": "code21"}),
        ("request 28 overlap", gql(book, {"v": "28", **days(21, 23)}, "b")),
        ("guest accepts", gql(accept, {"c": "@code21"}, "b")),
        ("host reservations a", gql(host_view, token="a")), ("host reservations b", gql(host_view, token="b")),
        ("host reservations nobody", gql(host_view)),
        ("accept", gql(accept, {"c": "@code21"}, "a")), ("accept again", gql(accept, {"c": "@code21"}, "a")),
        ("decline an accepted one", gql(decline, {"c": "@code21"}, "a")),
        ("staff picks up a host vehicle", gql(pick_up, {"c": "@code21"}, "staff")),
        ("request 28 later", {**gql(book, {"v": "28", **days(25, 26)}, "b"), "save": "code22"}),
        ("decline", gql(decline, {"c": "@code22"}, "a")), ("decline again", gql(decline, {"c": "@code22"}, "a")),
        ("request 28 to cancel", {**gql(book, {"v": "28", **days(27, 28)}, "b"), "save": "code23"}),
        ("guest cancels a request", gql(cancel, {"c": "@code23"}, "b")), ("accept a cancelled request", gql(accept, {"c": "@code23"}, "a")),
        ("free after decline and cancel", gql(quote, {"v": "28", **days(25, 28)}, "b")),
    ]


def review_steps() -> list[tuple[str, dict]]:
    """P10, after host_steps: vehicle 27 is "a"'s (Jane), booked at once; b is the guest. One trip with both reviews, then a second one
    on the same days (card P10-L1: the return ends the hold), which stays without reviews."""
    review = " id authorRole author { displayName } stars text createdAt public "
    book = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode status subtotalCents } }"
    pick_up = "mutation($c: String!) { pickUp(confirmationCode: $c, odometer: 100, fuel: 8) { status } }"
    back = "mutation($c: String!) { returnVehicle(confirmationCode: $c, odometer: 250, fuel: 8) { status subtotalCents lateFeeCents finalTotalCents paymentPending } }"
    submit = "mutation($c: String!, $s: Int!, $t: String) { submitReview(confirmationCode: $c, stars: $s, text: $t) {" + review + "} }"
    hide = "mutation($id: ID!) { hideReview(reviewId: $id) { id public } }"
    view = "query($c: String!) { reservation(confirmationCode: $c) { status myReview {" + review + "} reviews {" + review + "} customerRating payments { kind amountCents } } }"
    host_view = "{ hostReservations { confirmationCode status customerRating myReview { id } reviews { id authorRole } } }"
    rating = "query($v: ID!) { vehicle(id: $v) { id rating reviewCount reviews {" + review + "} } }"
    page = "query($v: ID!, $f: Int, $a: ID) { vehicle(id: $v) { reviews(first: $f, after: $a) { id } } }"
    earnings = "{ hostEarnings { reservation { confirmationCode } returnedAt baseCents platformFeeCents earningCents } }"
    days = {"p": (TODAY + timedelta(days=40)).strftime("%Y-%m-%dT10:00:00Z"), "r": (TODAY + timedelta(days=42)).strftime("%Y-%m-%dT10:00:00Z")}
    return [
        ("review trip booked", {**gql(book, {"v": "27", **days}, "b"), "save": "code30"}),
        ("review before the pick-up", gql(submit, {"c": "@code30", "s": 5}, "b")),
        ("review trip picked up", gql(pick_up, {"c": "@code30"}, "a")),
        ("review while active", gql(submit, {"c": "@code30", "s": 5}, "a")),
        ("earnings before a return", gql(earnings, token="a")),
        ("review trip returned", gql(back, {"c": "@code30"}, "a")),
        ("review nobody", gql(submit, {"c": "@code30", "s": 5})),
        ("review by a stranger", gql(submit, {"c": "@code30", "s": 5}, "staff")),
        ("review no such reservation", gql(submit, {"c": "SQ-NOPE00", "s": 5}, "b")),
        ("review 0 stars", gql(submit, {"c": "@code30", "s": 0}, "b")), ("review 6 stars", gql(submit, {"c": "@code30", "s": 6}, "b")),
        ("review text too long", gql(submit, {"c": "@code30", "s": 5, "t": "x" * 5000}, "b")),
        ("review with a control character", gql(submit, {"c": "@code30", "s": 5, "t": "a\u0007b"}, "b")),
        ("review by the guest", gql(submit, {"c": "@code30", "s": 5, "t": "  Clean car, easy pick-up.  "}, "b")),
        ("review by the guest again", gql(submit, {"c": "@code30", "s": 1}, "b")),
        ("one review: the guest's view", gql(view, {"c": "@code30"}, "b")),
        ("one review: the host's view", gql(host_view, token="a")),
        ("one review: the vehicle", gql(rating, {"v": "27"})),
        ("review by the host", gql(submit, {"c": "@code30", "s": 4, "t": "On time."}, "a")),
        ("both reviews: the guest's view", gql(view, {"c": "@code30"}, "b")),
        ("both reviews: the vehicle", gql(rating, {"v": "27"})),
        ("both reviews: the search", gql("{ vehicles(ownerType: HOST) { id rating reviewCount } }")),
        ("review page of one", gql(page, {"v": "27", "f": 1})), ("review page after it", gql(page, {"v": "27", "f": 1, "a": "1"})),
        ("review page of none", gql(page, {"v": "27", "f": 0})), ("review page after nothing", gql(page, {"v": "27", "a": "x"})),
        ("same days again after the return", {**gql(book, {"v": "27", **days}, "b"), "save": "code31"}),
        ("the host sees the guest rating", gql(host_view, token="a")),
        ("hide nobody", gql(hide, {"id": "1"})), ("hide as the guest", gql(hide, {"id": "1"}, "b")),
        ("hide no such review", gql(hide, {"id": "999"}, "admin")), ("hide not an id", gql(hide, {"id": "x"}, "admin")),
        ("hide the guest's review", gql(hide, {"id": "1"}, "admin")), ("hide it again", gql(hide, {"id": "1"}, "admin")),
        ("hidden: the vehicle", gql(rating, {"v": "27"})),
        ("hidden: the guest's view", gql(view, {"c": "@code30"}, "b")),
        ("earnings of the host", gql(earnings, token="a")), ("earnings of a guest", gql(earnings, token="b")),
        ("earnings nobody", gql(earnings)),
    ]


def set_time(db_file: str, confirmation_code: str, column: str, ago: timedelta) -> None:
    text = (datetime.now(timezone.utc) - ago).strftime("%Y-%m-%d %H:%M:%S.000000")
    with closing(sqlite3.connect(db_file, timeout=10)) as db, db:
        if db.execute(f"UPDATE reservations SET {column} = ? WHERE confirmation_code = ?", (text, confirmation_code)).rowcount != 1:
            raise RuntimeError(f"no reservation {confirmation_code} in {db_file}")


VARIABLE_KEYS = {"confirmationCode": "code", "createdAt": "time", "expiresAt": "time", "pickedUpAt": "time", "returnedAt": "time", "retiredAt": "time"}


USER_PARENTS = ("user", "customer", "me", "updateProfile", "host", "owner")
RESERVATION_PARENTS = ("createReservation", "reservation", "reservations", "cancelReservation", "staffReservations", "pickUp", "returnVehicle",
                       "createClassReservation", "changeReservationDates", "hostReservations", "acceptReservation", "declineReservation",
                       "hostCancelReservation")


def normalize(body, names: dict) -> object:
    """Tokens, confirmation codes, createdAt and the ids of users and reservations become numbered placeholders."""
    def walk(v, parent_key=None, typename=None):
        if isinstance(v, dict):
            kind = v.get("__typename") or typename
            out = {}
            for k, x in v.items():
                if k == "token" and isinstance(x, str):  # opaque: equal or not depends on the second it was issued
                    out[k] = "<token>"
                elif k == "at" and isinstance(x, str):  # the time of a payment
                    out[k] = "<at>"
                elif k in VARIABLE_KEYS and isinstance(x, str):
                    # createdAt with its reservation: two created in the same second on one stack only are no difference
                    value = f"{v.get('id')} {k} {x}" if VARIABLE_KEYS[k] == "time" else x
                    out[k] = names.setdefault((VARIABLE_KEYS[k], value), f"<{VARIABLE_KEYS[k]}{sum(1 for n in names if n[0] == VARIABLE_KEYS[k]) + 1}>")
                elif k == "id" and isinstance(x, str) and parent_key in USER_PARENTS + RESERVATION_PARENTS:
                    kind_name = "user" if parent_key in USER_PARENTS else "res"
                    out[k] = names.setdefault((kind_name, x), f"<{kind_name}{sum(1 for n in names if n[0] == kind_name) + 1}>")
                else:
                    out[k] = walk(x, k if not isinstance(x, list) else k, kind)
            return out
        if isinstance(v, list):
            return [walk(x, parent_key, typename) for x in v]
        return v
    return walk(body)


def answer_of(r: httpx.Response, names: dict) -> dict:
    try:
        body = normalize(r.json(), names)
    except ValueError:
        body = {"<not json>": r.text[:200]}
    text = json.dumps(body)
    for (kind, value), placeholder in names.items():
        if kind == "code":  # also inside messages, e.g. "no reservation 'SQ-...'"
            text = text.replace(value, placeholder)
    body = json.loads(text)
    return {"status": r.status_code, "content-type": (r.headers.get("content-type") or "").split(";")[0].strip(),
            "retry-after": r.headers.get("retry-after"), "body": body}


def run_scenario(base_url: str, booking_db: str | None = None) -> dict[str, dict]:
    tokens, codes, names, answers = {}, {}, {}, {}
    with httpx.Client(base_url=base_url, timeout=30) as client:
        for name, req in scenario():
            headers = {}
            if "set_time" in req:
                code, column, ago = req["set_time"]
                if code in codes:
                    set_time(booking_db, codes[code], column, ago)
                answers[name] = {"set": True} if code in codes else {"not run": "no reservation code"}
                continue
            if req.get("token"):
                if req["token"] not in tokens:  # its register or login failed: that answer is compared already
                    answers[name] = {"not run": f"no token {req['token']}"}
                    continue
                headers["Authorization"] = f"Bearer {tokens[req['token']]}"
            needed = re.findall(r'"@(code\d+)"', json.dumps(req.get("json")))
            if any(code not in codes for code in needed):  # that booking failed
                answers[name] = {"not run": "no reservation code"}
                continue
            if req.get("raw_auth"):
                headers["Authorization"] = req["raw_auth"]
            kwargs = {"headers": headers}
            if "json" in req:
                text = json.dumps(req["json"])
                for code in needed:
                    text = text.replace(f'"@{code}"', json.dumps(codes[code]))
                kwargs["json"] = json.loads(text)
            elif "content" in req:
                kwargs["content"] = req["content"]
                headers["content-type"] = req["type"]
            r = client.request(req["method"], req["path"], **kwargs)
            try:
                data = (r.json() or {}).get("data") or {}
            except (ValueError, AttributeError):
                data = {}
            for who in ("a", "b"):
                if name == f"register {who}" and data.get("register"):
                    tokens[who] = data["register"]["token"]
            if req.get("save_token") and data.get("login"):
                tokens[req["save_token"]] = data["login"]["token"]
            booked = data.get("createReservation") or data.get("createClassReservation")
            if req.get("save") and booked:
                codes[req["save"]] = booked["confirmationCode"]
            answers[name] = answer_of(r, names)
    return answers


def differences(python: dict[str, dict], java: dict[str, dict]) -> list[str]:
    """One line per step whose answers differ and is not ACCEPTED."""
    out = []
    for name in python:
        if python[name] != java.get(name) and name not in ACCEPTED:
            out.append(f"{name}:\n    python {json.dumps(python[name], sort_keys=True)}\n    java   {json.dumps(java.get(name), sort_keys=True)}")
    return out


def not_run(python: dict[str, dict], java: dict[str, dict]) -> list[str]:
    """One line per step a stack skipped: an equal failure on both sides compares nothing, so it is not parity."""
    out = []
    for name in python:
        why = {stack: answers.get(name, {}).get("not run") for stack, answers in (("python", python), ("java", java))}
        if any(why.values()):
            out.append(f"{name}: " + ", ".join(f"{stack} {w or 'ran'}" for stack, w in why.items()))
    return out


def no_show_missing(answers: dict[str, dict]) -> bool:
    """True when the overdue reservation did not become NO_SHOW: two stacks that both do nothing are no parity (review PR #12 round 5)."""
    return '"NO_SHOW"' not in json.dumps(answers.get("no-show state"))


def collect(stack: str) -> dict[str, dict]:
    sys.path.insert(0, str(REPO / "scripts"))
    import dev
    import verify

    with tempfile.TemporaryDirectory(prefix="sequoia-parity-", ignore_cleanup_errors=True) as tmp:
        scheme = "jdbc:sqlite:" if stack == "java" else "sqlite+aiosqlite:///"
        folder = pathlib.Path(tmp).as_posix()
        env = {"USER_DB_URL": f"{scheme}{folder}/user.db", "BOOKING_DB_URL": f"{scheme}{folder}/booking.db",
               "FLEET_DB_URL": f"{scheme}{folder}/fleet.db", "PAYMENT_DB_URL": f"{scheme}{folder}/payment.db", "STACK": stack, "SEED_STAFF_EMAIL": "", "SEED_ADMIN_EMAIL": "",
               "NO_SHOW_GRACE_HOURS": "24"}  # the scenario moves a pick-up 25 hours back
        saved = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            with dev.start_stack(stack) as running:
                verify.seed_staff(running, STAFF_EMAIL)
                verify.seed_admin(running, ADMIN_EMAIL)
                return run_scenario(f"http://localhost:{PORT_BASE[stack]}", f"{folder}/booking.db")
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def main() -> int:
    if os.environ.get("SEQUOIA_REUSE") == "1":  # running services: the scenario would write into their data
        print("parity.py starts its own stacks on empty SQLite files; unset SEQUOIA_REUSE and stop the running services.")
        return 2
    os.environ.setdefault("JWT_SECRET", secrets.token_hex(32))
    python = collect("python")
    java = collect("java")
    problems = differences(python, java)
    for p in problems:
        print(f"DIFFERENT {p}")
    skipped = not_run(python, java)
    for s in skipped:
        print(f"NOT RUN {s}")
    idle = [stack for stack, answers in (("python", python), ("java", java)) if no_show_missing(answers)]
    for stack in idle:
        print(f"NO NO_SHOW {stack}: step 'no-show state' does not answer NO_SHOW")
    for name, why in ACCEPTED.items():
        print(f"accepted difference {name}: {why}")
    print(f"{len(python)} steps, {len(problems)} different, {len(skipped)} not run" + ("" if problems or skipped or idle else ": PARITY OK"))
    return 1 if problems or skipped or idle else 0


if __name__ == "__main__":
    sys.exit(main())
