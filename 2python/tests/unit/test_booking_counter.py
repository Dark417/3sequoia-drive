"""P5-F4-T1: staffReservations, pickUp, returnVehicle, with a fixed clock."""
import asyncio
import sqlite3
from datetime import datetime, timedelta

import pytest
from test_booking_schema import ALICE, BOB, CANCEL, CREATE, NOW, ONE, R, as_customer, ctx, error_of, run  # noqa: F401

from booking_service.db import init_db, make_engine, make_session_factory
from booking_service.models import Reservation
from booking_service.schema import schema
from booking_service.user_client import UserServiceUnreachableError
from sequoia_common.scalars import parse_datetime

FIELDS = "confirmationCode status pickedUpAt returnedAt odometerOut odometerIn fuelOut fuelIn lateFeeCents finalTotalCents"
PICK_UP = "mutation($c: String!, $o: Int!, $f: Int!) { pickUp(confirmationCode: $c, odometer: $o, fuel: $f) { " + FIELDS + " } }"
RETURN = PICK_UP.replace("pickUp(", "returnVehicle(")
FIND = "query($c: String, $e: String) { staffReservations(confirmationCode: $c, email: $e) { confirmationCode customer { id } } }"
W1 = {"p": "2030-06-01T10:00:00Z", "r": R}


@pytest.fixture
def staff(ctx):  # noqa: F811
    return {**as_customer(ctx, "99"), "is_staff": True}


@pytest.fixture
async def code(ctx):  # noqa: F811
    return (await run(ctx, CREATE, v="1", **W1))["createReservation"]["confirmationCode"]


async def test_pick_up_then_return_late(ctx, staff, code):  # noqa: F811
    ctx["clock"].now = parse_datetime("2030-06-01T10:05:00.9Z")
    out = (await run(staff, PICK_UP, c=code, o=100, f=8))["pickUp"]
    assert out == {"confirmationCode": code, "status": "ACTIVE", "pickedUpAt": "2030-06-01T10:05:00Z", "odometerOut": 100, "fuelOut": 8,
                   "returnedAt": None, "odometerIn": None, "fuelIn": None, "lateFeeCents": None, "finalTotalCents": None}
    ctx["clock"].now = parse_datetime(R) + timedelta(minutes=30)
    back = (await run(staff, RETURN, c=code, o=250, f=3))["returnVehicle"]
    booked = (await run(ctx, "query($c: String!) { reservation(confirmationCode: $c) { dailyRateCents totalCents } }", c=code))["reservation"]
    fee = -(-booked["dailyRateCents"] // 6)
    assert back == {**out, "status": "COMPLETED", "returnedAt": "2030-06-04T10:30:00Z", "odometerIn": 250, "fuelIn": 3,
                    "lateFeeCents": fee, "finalTotalCents": booked["totalCents"] + fee}


async def test_a_returned_vehicle_can_be_booked_again_at_once(ctx, staff, code):  # noqa: F811
    """Card P10-L1 = A: the hold ends at the return, not at the old returnAt (three days later here)."""
    await run(staff, PICK_UP, c=code, o=1, f=1)
    assert await error_of(as_customer(ctx, BOB), CREATE, v="1", p="2030-06-02T10:00:00Z", r=R) == "VEHICLE_UNAVAILABLE"
    ctx["clock"].now = parse_datetime("2030-06-01T12:00:00Z")
    await run(staff, RETURN, c=code, o=1, f=1)
    again = (await run(as_customer(ctx, BOB), CREATE, v="1", p="2030-06-02T10:00:00Z", r=R))["createReservation"]
    assert again["confirmationCode"] != code


async def test_the_fee_is_counted_in_the_whole_seconds_that_are_shown(ctx, staff, code):  # noqa: F811
    await run(staff, PICK_UP, c=code, o=1, f=1)
    ctx["clock"].now = parse_datetime(R) + timedelta(minutes=29, microseconds=999_999)
    assert (await run(staff, RETURN, c=code, o=1, f=1))["returnVehicle"]["lateFeeCents"] == 0


async def test_order_of_the_checks(ctx, staff, code):  # noqa: F811
    for q in (PICK_UP, RETURN):
        assert await error_of(as_customer(ctx, None), q, c=code, o=-1, f=1) == "UNAUTHENTICATED"
        assert await error_of(ctx, q, c=code, o=-1, f=1) == "FORBIDDEN"
        assert await error_of(staff, q, c="SQ-NOPE00", o=-1, f=1) == "INVALID_READING"
        assert await error_of(staff, q, c="SQ-NOPE00", o=1, f=9) == "INVALID_READING"
        assert await error_of(staff, q, c="SQ-NOPE00", o=1, f=1) == "RESERVATION_NOT_FOUND"
    assert await error_of(staff, RETURN, c=code, o=1, f=1) == "INVALID_TRANSITION"
    await run(staff, PICK_UP, c=code, o=100, f=8)
    assert await error_of(staff, PICK_UP, c=code, o=100, f=8) == "INVALID_TRANSITION"
    assert await error_of(staff, RETURN, c=code, o=99, f=8) == "INVALID_READING"
    await run(staff, RETURN, c=code, o=100, f=8)
    assert await error_of(staff, RETURN, c=code, o=99, f=8) == "INVALID_TRANSITION"  # before the comparison with pick-up


async def test_of_many_returns_at_once_one_wins(staff, code):
    await run(staff, PICK_UP, c=code, o=1, f=1)
    answers = await asyncio.gather(*(schema.execute(RETURN, variable_values={"c": code, "o": 10 + i, "f": 1}, context_value=staff)
                                     for i in range(8)))
    [won] = [a.data["returnVehicle"] for a in answers if not a.errors]
    assert [a.errors[0].extensions["code"] for a in answers if a.errors] == ["INVALID_TRANSITION"] * 7
    [kept] = (await run(staff, "query($c: String) { staffReservations(confirmationCode: $c) { odometerIn } }", c=code))["staffReservations"]
    assert kept["odometerIn"] == won["odometerIn"]


async def test_find(ctx, staff, code):  # noqa: F811
    bob = (await run(as_customer(ctx, BOB), CREATE, v="2", **W1))["createReservation"]["confirmationCode"]
    ctx["users"].emails = {"alice@example.com": ALICE, "new@example.com": "5"}
    mine, his = {"confirmationCode": code, "customer": {"id": ALICE}}, {"confirmationCode": bob, "customer": {"id": BOB}}
    assert (await run(staff, FIND, e="alice@example.com"))["staffReservations"] == [mine]
    assert (await run(staff, FIND, c=bob))["staffReservations"] == [his]
    for nothing in ({"e": "new@example.com"}, {"e": "who@example.com"}, {"c": "SQ-NOPE00"}, {"c": code.lower()}):
        assert (await run(staff, FIND, **nothing))["staffReservations"] == [], nothing
    assert await error_of(staff, FIND) == "BAD_USER_INPUT"
    assert await error_of(staff, FIND, c=code, e="alice@example.com") == "BAD_USER_INPUT"
    assert await error_of(ctx, FIND) == "FORBIDDEN"
    ctx["users"].error = UserServiceUnreachableError("x")
    assert await error_of(staff, FIND, e="alice@example.com") is None  # an error without a code, not an empty list


async def test_a_code_that_is_not_valid_unicode_is_an_unknown_code(ctx, staff, code):  # noqa: F811
    bad = code + "\ud800"  # JSON can carry a lone surrogate, SQLite cannot
    assert (await run(staff, FIND, c=bad))["staffReservations"] == []
    assert (await run(ctx, ONE, c=bad))["reservation"] is None
    assert await error_of(ctx, CANCEL, c=bad) == "RESERVATION_NOT_FOUND"
    for q in (PICK_UP, RETURN):
        assert await error_of(staff, q, c=bad, o=1, f=1) == "RESERVATION_NOT_FOUND"
    result = await schema.execute(CANCEL, variable_values={"c": "SQ-'"}, context_value=ctx)
    assert result.errors[0].message == "no reservation 'SQ-''"  # the text as it came, as in 1java: not Python's repr


async def test_a_database_from_before_p5_gets_the_columns(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as c:
        new = ("picked_up_at", "returned_at", "odometer_out", "odometer_in", "fuel_out", "fuel_in", "late_fee_cents", "final_total_cents")
        old = [col for col in Reservation.__table__.columns if col.name not in new]
        c.execute("CREATE TABLE reservations (" + ", ".join(f"{col.name} {col.type.compile()} NOT NULL" for col in old) + ", PRIMARY KEY (id))")
        values = {"id": "r1", "confirmation_code": "SQ-OLD234", "vehicle_id": "1", "customer_id": "1", "status": "CONFIRMED"}
        c.execute(f"INSERT INTO reservations VALUES ({', '.join('?' * len(old))})",
                  [values.get(col.name, "2030-01-01 00:00:00.000000" if "_at" in col.name else 1) for col in old])
    engine = make_engine(f"sqlite+aiosqlite:///{path.as_posix()}")
    await init_db(engine)
    await init_db(engine)
    async with make_session_factory(engine)() as s:
        row = await s.get(Reservation, "r1")
    await engine.dispose()
    assert (row.picked_up_at, row.final_total_cents, row.created_at.year) == (None, None, NOW.year)
    assert isinstance(row.created_at, datetime)
