import asyncio
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone

import grpc
import pytest
from sqlalchemy import text

from booking_service import schema as booking_schema
from booking_service.db import init_db, make_engine, make_session_factory
from booking_service.fleet_client import FleetClient, FleetUnreachableError
from booking_service.schema import schema
from booking_service.user_client import Customer, UserServiceError, UserServiceUnreachableError

NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)
ALICE, BOB = "1", "2"  # customer ids, as the token's sub would carry them
P, R = "2030-06-01T10:00:00Z", "2030-06-04T10:00:00Z"
FIELDS = "id confirmationCode status pickupAt returnAt days dailyRateCents subtotalCents taxCents totalCents createdAt vehicle { id }"
QUOTE = "query($v: ID!, $p: DateTime!, $r: DateTime!) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r) { days dailyRateCents subtotalCents taxCents totalCents pickupAt returnAt vehicle { id } } }"
CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { " + FIELDS + " } }"
CANCEL = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { " + FIELDS + " } }"
LIST = "{ reservations { confirmationCode status createdAt } }"
ONE = "query($c: String!) { reservation(confirmationCode: $c) { confirmationCode status customer { id } } }"


class SpyFleet(FleetClient):
    """The real client, recording which reservation ids were released and how often fleet was asked anything."""

    def __init__(self, channel):
        super().__init__(channel)
        self.released: list[str] = []
        self.calls = 0
        self.timeouts: list[float] = []  # of GetVehicle and CreateHold, when the caller gave one

    async def get_vehicle(self, vehicle_id, *timeout):
        self.calls += 1
        self.timeouts += timeout
        return await super().get_vehicle(vehicle_id, *timeout)

    async def create_hold(self, *args, **more):
        self.calls += 1
        self.timeouts += args[4:]
        return await super().create_hold(*args, **more)

    async def release_hold(self, reservation_id, *timeout):
        self.released.append(reservation_id)
        await super().release_hold(reservation_id, *timeout)


class FakeUsers:
    """user-service's answers: every id and email is a customer, unless `missing`; `expires` is the licence date."""

    def __init__(self):
        self.expires = None
        self.missing = False
        self.delay = 0.0
        self.error = None
        self.emails: dict[str, str] = {}

    async def get_customer(self, customer_id, timeout):
        self.timeout = timeout
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return None if self.missing else Customer(customer_id, self.expires)

    async def find_by_email(self, email):
        if self.error:
            raise self.error
        return Customer(self.emails[email], None) if email in self.emails else None


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
async def ctx(tmp_path, fleet_channel, payments):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'booking.db').as_posix()}")
    await init_db(engine)
    yield {"session_factory": make_session_factory(engine), "fleet": SpyFleet(fleet_channel), "users": FakeUsers(), "payments": payments, "clock": Clock(NOW), "customer_id": ALICE}
    await engine.dispose()


async def run(ctx, query, **variables):
    result = await schema.execute(query, variable_values=variables, context_value=ctx)
    assert result.errors is None, result.errors
    return result.data


async def error_of(ctx, query, **variables):
    result = await schema.execute(query, variable_values=variables, context_value=ctx)
    assert result.errors, result.data
    return (result.errors[0].extensions or {}).get("code")


async def rate_of(ctx, vehicle_id="1"):
    return (await ctx["fleet"].get_vehicle(vehicle_id)).daily_rate_cents


async def test_quote(ctx):
    q = (await run(ctx, QUOTE, v="1", p="2030-06-01T05:00:00-05:00", r=R))["quote"]
    rate = await rate_of(ctx)
    assert q["days"] == 3 and q["dailyRateCents"] == rate and q["subtotalCents"] == 3 * rate
    assert q["totalCents"] == q["subtotalCents"] + q["taxCents"]
    assert (q["pickupAt"], q["returnAt"], q["vehicle"]) == (P, R, {"id": "1"})


async def test_create_reservation(ctx):
    r = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]
    assert r["status"] == "CONFIRMED" and r["vehicle"] == {"id": "1"}
    assert r["confirmationCode"].startswith("SQ-") and len(r["confirmationCode"]) == 9
    assert r["createdAt"] == "2030-01-01T00:00:00Z"
    assert r["totalCents"] == (await run(ctx, QUOTE, v="1", p=P, r=R))["quote"]["totalCents"]
    one = (await run(ctx, "query($c: String!) { reservation(confirmationCode: $c) { " + FIELDS + " } }", c=r["confirmationCode"]))
    assert one["reservation"] == r
    assert await error_of(ctx, CREATE, v="1", p="2030-06-02T10:00:00Z", r="2030-06-05T10:00:00Z") == "VEHICLE_UNAVAILABLE"
    assert (await run(ctx, CREATE, v="1", p=R, r="2030-06-05T10:00:00Z"))["createReservation"]["status"] == "CONFIRMED"


async def test_reservations_newest_first(ctx):
    for i in range(3):
        ctx["clock"].now = NOW + timedelta(minutes=i)
        await run(ctx, CREATE, v=str(i + 1), p=P, r=R)
    created = [r["createdAt"] for r in (await run(ctx, LIST))["reservations"]]
    assert created == ["2030-01-01T00:02:00Z", "2030-01-01T00:01:00Z", "2030-01-01T00:00:00Z"]


async def test_insert_failure_releases_the_hold(ctx, monkeypatch):
    first = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]
    # Every new code collides with the existing one, so step 6 fails after the hold was taken.
    monkeypatch.setattr(booking_schema, "new_confirmation_code", lambda: first["confirmationCode"])
    result = await schema.execute(CREATE, variable_values={"v": "2", "p": P, "r": R}, context_value=ctx)
    assert result.errors and not (result.errors[0].extensions or {}).get("code")
    assert len(ctx["fleet"].released) == 1
    monkeypatch.undo()
    assert (await run(ctx, CREATE, v="2", p=P, r=R))["createReservation"]["status"] == "CONFIRMED"  # vehicle 2 is free


async def test_a_code_drawn_again_reaches_the_hold(ctx, monkeypatch):
    """P6, card D4: fleet names the reservation to an Admin whose maintenance is refused."""
    first = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["confirmationCode"]
    codes = iter([first, first, "SQ-THIRD2"])
    monkeypatch.setattr(booking_schema, "new_confirmation_code", lambda: next(codes))
    sent = []
    create_hold = ctx["fleet"].create_hold

    async def spy(*args, **more):
        sent.append((args[3], more["confirmation_code"]))
        await create_hold(*args, **more)

    monkeypatch.setattr(ctx["fleet"], "create_hold", spy)
    r = (await run(ctx, CREATE, v="2", p=P, r=R))["createReservation"]
    assert r["confirmationCode"] == "SQ-THIRD2"
    assert sent == [(r["id"], first), (r["id"], first), (r["id"], "SQ-THIRD2")]


async def test_cancel_frees_the_vehicle(ctx):
    r = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]
    c = (await run(ctx, CANCEL, c=r["confirmationCode"]))["cancelReservation"]
    assert c == {**r, "status": "CANCELLED"}
    assert ctx["fleet"].released == [r["id"]]
    assert await error_of(ctx, CANCEL, c=r["confirmationCode"]) == "CANNOT_CANCEL"
    assert (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["status"] == "CONFIRMED"
    statuses = sorted(x["status"] for x in (await run(ctx, LIST))["reservations"])
    assert statuses == ["CANCELLED", "CONFIRMED"]


async def test_cannot_cancel_after_pickup(ctx):
    r = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]
    ctx["clock"].now = datetime(2030, 6, 1, 10, tzinfo=timezone.utc)  # exactly pickup time
    assert await error_of(ctx, CANCEL, c=r["confirmationCode"]) == "CANNOT_CANCEL"
    assert ctx["fleet"].released == []


async def test_unknown_confirmation_code(ctx):
    assert (await run(ctx, '{ reservation(confirmationCode: "SQ-NOPE00") { id } }'))["reservation"] is None
    assert await error_of(ctx, CANCEL, c="SQ-NOPE00") == "RESERVATION_NOT_FOUND"


@pytest.mark.parametrize("operation", [QUOTE, CREATE], ids=["quote", "create"])
@pytest.mark.parametrize(
    "vehicle, pickup, ret, code",
    [
        ("1", P, P, "INVALID_DATES"),
        ("1", R, P, "INVALID_DATES"),
        ("1", "2029-12-31T23:59:59Z", R, "PICKUP_IN_PAST"),
        ("1", P, "2030-07-01T10:00:01Z", "RENTAL_TOO_LONG"),
        ("999999", "2029-12-31T00:00:00Z", R, "PICKUP_IN_PAST"),  # local checks before the lookup
        ("999999", P, R, "VEHICLE_NOT_FOUND"),
        ("abc", P, R, "VEHICLE_NOT_FOUND"),
        ("", P, R, "VEHICLE_NOT_FOUND"),
        ("1\ud800", P, R, "VEHICLE_NOT_FOUND"),
    ],
)
async def test_error_codes(ctx, operation, vehicle, pickup, ret, code):
    assert await error_of(ctx, operation, v=vehicle, p=pickup, r=ret) == code
    assert ctx["fleet"].released == []


async def test_datetime_without_offset_is_rejected(ctx):
    result = await schema.execute(QUOTE, variable_values={"v": "1", "p": "2030-06-01T10:00:00", "r": R}, context_value=ctx)
    assert result.errors


async def test_fleet_unreachable_is_not_a_business_error(ctx):
    async with grpc.aio.insecure_channel("localhost:1") as dead:
        ctx["fleet"] = FleetClient(dead)
        for op in (QUOTE, CREATE):
            assert await error_of(ctx, op, v="1", p=P, r=R) is None


def as_customer(ctx, customer_id):
    return {**ctx, "customer_id": customer_id}


async def test_reservation_customer_is_the_signed_in_one(ctx):
    r = (await run(ctx, "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { customer { id } } }", v="1", p=P, r=R))
    assert r["createReservation"]["customer"] == {"id": ALICE}


@pytest.mark.parametrize("customer_id", [None, ""])
@pytest.mark.parametrize(
    "operation, variables",
    [
        (LIST, {}),
        (ONE, {"c": "SQ-AAAAAA"}),
        (CANCEL, {"c": "SQ-AAAAAA"}),
        (CREATE, {"v": "1", "p": P, "r": R}),
        (CREATE, {"v": "999999", "p": R, "r": P}),  # identity before any input check
    ],
    ids=["list", "get", "cancel", "create", "create-bad-input"],
)
async def test_nobody_signed_in_is_unauthenticated(ctx, customer_id, operation, variables):
    anon = as_customer(ctx, customer_id)
    assert await error_of(anon, operation, **variables) == "UNAUTHENTICATED"
    assert ctx["fleet"].calls == 0  # refused before fleet was asked anything


async def test_quote_needs_nobody(ctx):
    assert (await run(as_customer(ctx, None), QUOTE, v="1", p=P, r=R))["quote"]["days"] == 3


# Cross-customer paths: each fails if the customer_id condition is dropped from its statement.
async def test_get_another_customers_reservation_is_null(ctx):
    code = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["confirmationCode"]
    assert (await run(as_customer(ctx, BOB), ONE, c=code))["reservation"] is None
    assert (await run(ctx, ONE, c=code))["reservation"]["customer"] == {"id": ALICE}


async def test_list_shows_only_my_reservations(ctx):
    mine = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["confirmationCode"]
    theirs = (await run(as_customer(ctx, BOB), CREATE, v="2", p=P, r=R))["createReservation"]["confirmationCode"]
    assert [r["confirmationCode"] for r in (await run(ctx, LIST))["reservations"]] == [mine]
    assert [r["confirmationCode"] for r in (await run(as_customer(ctx, BOB), LIST))["reservations"]] == [theirs]


async def test_cancel_another_customers_reservation_is_not_found(ctx):
    code = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["confirmationCode"]
    assert await error_of(as_customer(ctx, BOB), CANCEL, c=code) == "RESERVATION_NOT_FOUND"
    assert (await run(ctx, ONE, c=code))["reservation"]["status"] == "CONFIRMED"
    assert ctx["fleet"].released == []


async def test_cancel_update_itself_is_scoped_to_the_customer(ctx):
    """The conditional UPDATE carries customer_id too; it does not rely on the SELECT before it."""
    r = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]
    assert await booking_schema._cancel_confirmed(ctx["session_factory"], r["id"], BOB) is None
    assert (await run(ctx, ONE, c=r["confirmationCode"]))["reservation"]["status"] == "CONFIRMED"
    assert (await booking_schema._cancel_confirmed(ctx["session_factory"], r["id"], ALICE)).status == "CANCELLED"
    assert (await run(ctx, ONE, c=r["confirmationCode"]))["reservation"]["status"] == "CANCELLED"


async def test_entity_lookup_is_scoped_to_the_customer(ctx):
    rid = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["id"]
    q = 'query($r: [_Any!]!) { _entities(representations: $r) { ... on Reservation { id } } }'

    def reps():  # Strawberry consumes __typename from the dict, so each call gets a fresh one
        return [{"__typename": "Reservation", "id": rid}]

    assert (await run(ctx, q, r=reps()))["_entities"] == [{"id": rid}]
    assert (await run(as_customer(ctx, BOB), q, r=reps()))["_entities"] == [None]
    assert (await run(as_customer(ctx, None), q, r=reps()))["_entities"] == [None]


async def test_business_error_is_one_info_line_without_arguments(ctx, caplog):
    caplog.set_level("INFO")
    assert await error_of(ctx, CANCEL, c="SQ-NOPE00") == "RESERVATION_NOT_FOUND"
    text = caplog.text
    assert "business error RESERVATION_NOT_FOUND on cancelReservation" in text
    assert "Traceback" not in text and "SQ-NOPE00" not in text
    assert [r.levelname for r in caplog.records if "business error" in r.getMessage()] == ["INFO"]


async def test_unexpected_error_keeps_its_traceback(ctx, monkeypatch, caplog):
    first = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]
    monkeypatch.setattr(booking_schema, "new_confirmation_code", lambda: first["confirmationCode"])
    caplog.clear()
    result = await schema.execute(CREATE, variable_values={"v": "2", "p": P, "r": R}, context_value=ctx)
    assert result.errors
    assert "Traceback" in caplog.text


# --- P5-F2-T2: the licence check -------------------------------------------------------------------

@pytest.mark.parametrize("expires, code", [
    (date(2030, 5, 31), "LICENSE_EXPIRED"), (date(2030, 6, 1), None), (date(2030, 6, 2), None), (None, None)])
async def test_only_a_licence_date_before_the_pickup_day_blocks(ctx, expires, code):
    ctx["users"].expires = expires
    if code is None:
        assert (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["status"] == "CONFIRMED"
    else:
        assert await error_of(ctx, CREATE, v="1", p=P, r=R) == code
        assert ctx["fleet"].calls == 0, "fleet is not even asked"


async def test_the_pickup_day_is_the_utc_day(ctx):
    ctx["users"].expires = date(2030, 6, 1)
    late_evening = "2030-06-01T20:00:00-06:00"  # 02:00Z on June 2
    assert await error_of(ctx, CREATE, v="1", p=late_evening, r=R) == "LICENSE_EXPIRED"


async def test_licence_errors_come_after_the_time_rules(ctx):
    ctx["users"].expires = date(2000, 1, 1)
    assert await error_of(ctx, CREATE, v="1", p=R, r=P) == "INVALID_DATES"
    assert await error_of(ctx, CREATE, v="999999", p=P, r=R) == "LICENSE_EXPIRED"


@pytest.mark.parametrize("error, text", [
    (UserServiceUnreachableError("GetCustomer failed: UNAVAILABLE"), "user-service is not reachable"),
    (UserServiceError("GetCustomer failed: INTERNAL"), "user-service gave an unexpected answer")])
async def test_without_user_service_nothing_is_booked(ctx, error, text):
    ctx["users"].error = error
    result = await schema.execute(CREATE, variable_values={"v": "1", "p": P, "r": R}, context_value=ctx)
    assert text in result.errors[0].message and not result.errors[0].extensions
    assert ctx["fleet"].calls == 0


async def test_a_token_that_outlived_its_account_cannot_book(ctx):
    ctx["users"].missing = True
    assert await error_of(ctx, CREATE, v="1", p=P, r=R) == "UNAUTHENTICATED"


# --- review PR #12 (2026-12-15), finding 1: the gateway gives up after 10 s ---------------------------

async def test_the_calls_of_one_booking_share_one_deadline(ctx):
    assert booking_schema.CREATE_CALLS_SECONDS + 5 < 10, "SQLite waits up to 5 s for the lock after the calls"
    ctx["users"].delay = 0.3
    await run(ctx, CREATE, v="1", p=P, r=R)
    total = booking_schema.CREATE_CALLS_SECONDS
    rate, hold = ctx["fleet"].timeouts
    assert ctx["users"].timeout <= total + 1e-6 and hold <= rate <= total - 0.25  # Windows: the clock moves in steps of about 16 ms


async def test_a_licence_answer_that_used_up_the_time_books_nothing(ctx, monkeypatch):
    monkeypatch.setattr(booking_schema, "CREATE_CALLS_SECONDS", 0.1)
    ctx["users"].delay = 0.2
    result = await schema.execute(CREATE, variable_values={"v": "1", "p": P, "r": R}, context_value=ctx)
    assert "GetVehicle failed: DEADLINE_EXCEEDED" in result.errors[0].message
    assert (await run(ctx, LIST))["reservations"] == []


async def test_a_hold_without_an_answer_is_released(ctx, monkeypatch):
    create_hold = ctx["fleet"].create_hold

    async def written_but_no_answer(*args, **more):
        await create_hold(*args, **more)
        raise FleetUnreachableError("CreateHold failed: DEADLINE_EXCEEDED")

    monkeypatch.setattr(ctx["fleet"], "create_hold", written_but_no_answer)
    result = await schema.execute(CREATE, variable_values={"v": "1", "p": P, "r": R}, context_value=ctx)
    assert "fleet-service is not reachable" in result.errors[0].message
    monkeypatch.undo()
    assert (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["status"] == "CONFIRMED", "the retry gets the vehicle"


async def test_a_class_hold_without_an_answer_is_released(ctx, monkeypatch):
    """P6. Location 2 has one SUV, so a hold that stays would show."""
    create = """mutation { createClassReservation(locationId: "2", vehicleClass: SUV, pickupAt: "%s", returnAt: "%s") { bookedClass vehicle { id } } }""" % (P, R)
    create_class_hold = ctx["fleet"].create_class_hold

    async def written_but_no_answer(*args, **more):
        await create_class_hold(*args, **more)
        raise FleetUnreachableError("CreateClassHold failed: DEADLINE_EXCEEDED")

    monkeypatch.setattr(ctx["fleet"], "create_class_hold", written_but_no_answer)
    result = await schema.execute(create, context_value=ctx)
    assert "fleet-service is not reachable" in result.errors[0].message
    monkeypatch.undo()
    assert (await run(ctx, create))["createClassReservation"] == {"bookedClass": "SUV", "vehicle": {"id": "9"}}
    assert await error_of(ctx, create) == "CLASS_UNAVAILABLE"


async def test_a_change_that_meets_a_cancel_says_cannot_change(ctx, monkeypatch):
    """P6: the cancel released the old hold, so fleet refuses the new one; that is no "vehicle unavailable"."""
    code = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["confirmationCode"]
    change = "mutation($c: String!, $p: DateTime!, $r: DateTime!) { changeReservationDates(confirmationCode: $c, pickupAt: $p, returnAt: $r) { id } }"
    create_hold = ctx["fleet"].create_hold

    async def cancelled_just_before(*args, **more):
        await run(ctx, CANCEL, c=code)
        await create_hold(*args, **more)

    monkeypatch.setattr(ctx["fleet"], "create_hold", cancelled_just_before)
    assert await error_of(ctx, change, c=code, p="2030-06-02T10:00:00Z", r="2030-06-05T10:00:00Z") == "CANNOT_CHANGE"


async def test_a_database_that_was_busy_for_too_long_books_nothing(ctx, monkeypatch):  # review round 4, finding 1
    monkeypatch.setattr(booking_schema, "CREATE_SECONDS", 0.3)
    other = sqlite3.connect(ctx["session_factory"].kw["bind"].url.database, isolation_level=None, check_same_thread=False)
    other.execute("BEGIN IMMEDIATE")
    asyncio.get_running_loop().call_later(0.6, other.execute, "ROLLBACK")  # sooner than SQLite gives up (5 s)
    result = await schema.execute(CREATE, variable_values={"v": "1", "p": P, "r": R}, context_value=ctx)
    other.close()
    assert "busy for too long" in result.errors[0].message
    assert (await run(ctx, LIST))["reservations"] == [] and len(ctx["fleet"].released) == 1
    monkeypatch.undo()
    assert (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["status"] == "CONFIRMED", "the retry gets the vehicle"


async def test_the_wait_of_the_commit_counts_too(ctx, monkeypatch):
    """Review PR #12 round 5, finding 1: somebody else is reading, so every statement goes through and only COMMIT waits."""
    monkeypatch.setattr(booking_schema, "CREATE_SECONDS", 0.5)
    reader = sqlite3.connect(ctx["session_factory"].kw["bind"].url.database, isolation_level=None, check_same_thread=False)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM reservations").fetchone()
    asyncio.get_running_loop().call_later(1.5, reader.execute, "ROLLBACK")  # sooner than SQLite gives up (5 s)
    began = time.monotonic()
    result = await schema.execute(CREATE, variable_values={"v": "1", "p": P, "r": R}, context_value=ctx)
    assert "busy for too long" in result.errors[0].message and time.monotonic() - began < 1.3
    await asyncio.sleep(1.5)
    reader.close()
    monkeypatch.undo()
    assert (await run(ctx, LIST))["reservations"] == [] and len(ctx["fleet"].released) == 1
    async with ctx["session_factory"]() as session:
        assert await session.scalar(text("PRAGMA busy_timeout")) == 5000, "the pooled connection waits as usual again"
    assert (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["status"] == "CONFIRMED", "the retry gets the vehicle"


# --- review PR #13 (2026-12-15), findings 2 and 5 -----------------------------------------------------

CHANGE_DATES = "mutation($c: String!, $p: DateTime!, $r: DateTime!) { changeReservationDates(confirmationCode: $c, pickupAt: $p, returnAt: $r) { id } }"
LATER = {"p": "2030-06-11T10:00:00Z", "r": "2030-06-12T10:00:00Z"}


async def stored_pickup(ctx, code) -> str:
    return (await run(ctx, "query($c: String!) { reservation(confirmationCode: $c) { pickupAt } }", c=code))["reservation"]["pickupAt"]


async def test_the_first_read_of_a_change_counts_for_its_deadline(ctx, monkeypatch):
    code = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["confirmationCode"]
    find = booking_schema._find

    async def slow(*args):
        await asyncio.sleep(0.3)  # no free connection
        return await find(*args)

    monkeypatch.setattr(booking_schema, "_find", slow)
    monkeypatch.setattr(booking_schema, "CHANGE_SECONDS", 0.3)
    result = await schema.execute(CHANGE_DATES, variable_values={"c": code, **LATER}, context_value=ctx)
    assert "busy for too long" in result.errors[0].message
    monkeypatch.undo()
    assert await stored_pickup(ctx, code) == P


async def test_the_first_read_of_a_swap_counts_for_its_deadline(ctx, monkeypatch):
    from booking_service import counter

    session = ctx["session_factory"]
    made = (await run(ctx, 'mutation($p: DateTime!, $r: DateTime!) { createClassReservation(locationId: "1", vehicleClass: COMPACT, pickupAt: $p, returnAt: $r)'
                           " { confirmationCode vehicle { id } } }", p=P, r=R))["createClassReservation"]
    read = counter._read

    async def slow(*args):
        await asyncio.sleep(0.3)
        return await read(*args)

    async def same_class(*_args, **_more):
        pass  # fleet lets any vehicle take the place

    monkeypatch.setattr(ctx["fleet"], "create_hold", same_class)
    monkeypatch.setattr(counter, "_read", slow)
    monkeypatch.setattr(counter, "SWAP_SECONDS", 0.3)
    with pytest.raises(TimeoutError, match="busy for too long"):
        await counter.pick_up(session, made["confirmationCode"], 1, 8, NOW, ctx["fleet"], "99")


async def test_the_pick_up_time_is_checked_again_when_the_change_is_written(ctx, monkeypatch):
    code = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["confirmationCode"]
    create_hold = ctx["fleet"].create_hold

    async def pickup_time_passes(*args, **more):
        await create_hold(*args, **more)
        ctx["clock"].now = datetime(2030, 6, 1, 10, tzinfo=timezone.utc)

    monkeypatch.setattr(ctx["fleet"], "create_hold", pickup_time_passes)
    assert await error_of(ctx, CHANGE_DATES, c=code, **LATER) == "CANNOT_CHANGE"
    assert await stored_pickup(ctx, code) == P
    assert len(ctx["fleet"].released) == 1, "the new hold"


# --- P7: line items, where a vehicle is booked, the price the customer saw ---------------------
PRICED = "confirmationCode totalCents lineItems { kind amountCents } pickupLocation { id } dropoffLocation { id }"
CHANGE_PRICED = "mutation($c: String!, $p: DateTime!, $r: DateTime!, $t: Int) { changeReservationDates(confirmationCode: $c, pickupAt: $p, returnAt: $r, expectedTotalCents: $t) { " + PRICED + " } }"
EXPECT = "mutation($v: ID!, $p: DateTime!, $r: DateTime!, $t: Int) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r, expectedTotalCents: $t) { " + PRICED + " } }"
MY_PRICED = "{ reservations { " + PRICED + " } }"


async def test_a_reservation_from_before_p7_shows_two_lines_and_gets_its_own_with_new_dates(ctx):
    r = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]
    async with ctx["session_factory"]() as session:  # as P6 left it
        await session.execute(text("DELETE FROM reservation_line_items"))
        await session.execute(text("UPDATE reservations SET pickup_location_id = NULL, dropoff_location_id = NULL"))
        await session.commit()
    old = (await run(ctx, MY_PRICED))["reservations"][0]
    assert [(i["kind"], i["amountCents"]) for i in old["lineItems"]] == [("RENTAL", r["subtotalCents"]), ("TAX", r["taxCents"])]
    assert old["pickupLocation"] is None and old["dropoffLocation"] is None
    for last in ("2030-06-05T10:00:00Z", "2030-06-03T10:00:00Z"):
        new = (await run(ctx, CHANGE_PRICED, c=r["confirmationCode"], p=P, r=last))["changeReservationDates"]
        assert [i["kind"] for i in new["lineItems"]] == ["RENTAL", "TAX"] and sum(i["amountCents"] for i in new["lineItems"]) == new["totalCents"]
        assert (await run(ctx, MY_PRICED))["reservations"] == [new]


async def test_a_price_the_customer_did_not_see_holds_nothing(ctx):
    total = (await run(ctx, QUOTE, v="1", p=P, r=R))["quote"]["totalCents"]
    assert await error_of(ctx, EXPECT, v="1", p=P, r=R, t=total - 1) == "PRICE_CHANGED"
    assert len(ctx["fleet"].released) == 1
    r = (await run(ctx, EXPECT, v="1", p=P, r=R, t=total))["createReservation"]
    calls = ctx["fleet"].calls
    assert await error_of(ctx, CHANGE_PRICED, c=r["confirmationCode"], p=P, r="2030-06-05T10:00:00Z", t=total) == "PRICE_CHANGED"
    assert ctx["fleet"].calls == calls, "said before fleet is asked"


async def test_a_vehicle_that_moved_after_the_price_was_asked_is_not_booked(ctx, monkeypatch):
    """The airport fee and the pick-up location would be those of the old place."""
    ask = ctx["fleet"].get_vehicle

    async def moved(*args):
        return (await ask(*args))._replace(location_id="2")

    monkeypatch.setattr(ctx["fleet"], "get_vehicle", moved)
    assert await error_of(ctx, CREATE, v="1", p=P, r=R) == "VEHICLE_UNAVAILABLE"


async def test_a_host_who_turns_instant_book_off_while_the_hold_is_written_gets_a_request(ctx, monkeypatch):
    """PR #15 finding 1: the offer read before the hold said instantBook, the host turned it off before the hold was written."""
    ask, reads = ctx["fleet"].get_vehicle, []

    async def host_changes_it(*args):
        reads.append(1)
        return (await ask(*args))._replace(owner_id="9", instant_book=len(reads) == 1)

    monkeypatch.setattr(ctx["fleet"], "get_vehicle", host_changes_it)
    assert (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["status"] == "PENDING"


async def test_a_request_that_became_too_late_while_the_hold_was_written_holds_nothing(ctx, monkeypatch):
    ask, reads = ctx["fleet"].get_vehicle, []

    async def host_changes_it(*args):
        reads.append(1)
        return (await ask(*args))._replace(owner_id="9", instant_book=len(reads) == 1)

    monkeypatch.setattr(ctx["fleet"], "get_vehicle", host_changes_it)
    soon, back = ((NOW + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in (1, 25))
    assert await error_of(ctx, CREATE, v="1", p=soon, r=back) == "TOO_LATE_TO_REQUEST"
    assert len(ctx["fleet"].released) == 1
    monkeypatch.setattr(ctx["fleet"], "get_vehicle", ask)
    assert (await run(ctx, CREATE, v="1", p=soon, r=back))["createReservation"]["status"] == "CONFIRMED", "the vehicle is free again"


# --- review PR #15 round 5 (2026-12-29), finding 1: card PR15-R5-1 = A ----------------------------------

QUOTE_CHANGE = "query($c: String!, $p: DateTime!, $r: DateTime!) { quoteChange(confirmationCode: $c, pickupAt: $p, returnAt: $r) { totalCents } }"


async def test_a_booking_the_host_must_approve_cannot_move_to_dates_the_host_never_saw(ctx, monkeypatch):
    ask, instant_book = ctx["fleet"].get_vehicle, [True]

    async def of_a_host(*args):
        return (await ask(*args))._replace(owner_id="9", instant_book=instant_book[0])

    monkeypatch.setattr(ctx["fleet"], "get_vehicle", of_a_host)
    code = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["confirmationCode"]
    instant_book[0] = False  # the same as a request the host accepted: CONFIRMED, and the host approves every booking
    assert await error_of(ctx, QUOTE_CHANGE, c=code, **LATER) == "CANNOT_CHANGE"
    assert await error_of(ctx, CHANGE_DATES, c=code, **LATER) == "CANNOT_CHANGE"
    assert await stored_pickup(ctx, code) == P
    instant_book[0] = True
    assert (await run(ctx, QUOTE_CHANGE, c=code, **LATER))["quoteChange"]["totalCents"] > 0
    await run(ctx, CHANGE_DATES, c=code, **LATER)
    assert await stored_pickup(ctx, code) == LATER["p"]


async def test_a_change_of_a_company_booking_does_not_ask_who_owns_the_vehicle(ctx):
    code = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]["confirmationCode"]
    calls = ctx["fleet"].calls
    await run(ctx, QUOTE_CHANGE, c=code, **LATER)
    assert ctx["fleet"].calls == calls


# --- review PR #15 round 6 (2026-12-31), finding 1: instantBook is read again once the replacement hold is written ----


async def test_a_host_who_turns_instant_book_off_while_the_dates_change_keeps_the_old_dates(ctx, monkeypatch):
    ask, answers = ctx["fleet"].get_vehicle, [True]

    async def of_a_host(*args):
        return (await ask(*args))._replace(owner_id="9", instant_book=answers.pop(0) if len(answers) > 1 else answers[0])

    monkeypatch.setattr(ctx["fleet"], "get_vehicle", of_a_host)
    made = (await run(ctx, CREATE, v="1", p=P, r=R))["createReservation"]
    answers[:] = [True, False]  # true at the first read; the host turns it off before the new hold is written
    assert await error_of(ctx, CHANGE_DATES, c=made["confirmationCode"], **LATER) == "CANNOT_CHANGE"
    assert await stored_pickup(ctx, made["confirmationCode"]) == P
    released = ctx["fleet"].released
    assert len(released) == 1 and released[0].startswith(made["id"] + "#"), "the new hold, not the old one"
    assert await error_of(ctx, CREATE, v="1", p=P, r=R) == "VEHICLE_UNAVAILABLE", "the old hold is still there"
    answers[:] = [True]
    await run(ctx, CREATE, v="1", p=LATER["p"], r=LATER["r"])  # the new dates are free again
