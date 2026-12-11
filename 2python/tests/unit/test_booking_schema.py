from datetime import datetime, timedelta, timezone

import grpc
import pytest

from booking_service import schema as booking_schema
from booking_service.db import init_db, make_engine, make_session_factory
from booking_service.fleet_client import FleetClient
from booking_service.schema import schema

NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)
P, R = "2030-06-01T10:00:00Z", "2030-06-04T10:00:00Z"
FIELDS = "id confirmationCode status pickupAt returnAt days dailyRateCents subtotalCents taxCents totalCents createdAt vehicle { id }"
QUOTE = "query($v: ID!, $p: DateTime!, $r: DateTime!) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r) { days dailyRateCents subtotalCents taxCents totalCents pickupAt returnAt vehicle { id } } }"
CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { " + FIELDS + " } }"
CANCEL = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { " + FIELDS + " } }"
LIST = "{ reservations { confirmationCode status createdAt } }"


class SpyFleet(FleetClient):
    """The real client, recording which reservation ids were released."""

    def __init__(self, channel):
        super().__init__(channel)
        self.released: list[str] = []

    async def release_hold(self, reservation_id):
        self.released.append(reservation_id)
        await super().release_hold(reservation_id)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
async def ctx(tmp_path, fleet_channel):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'booking.db').as_posix()}")
    await init_db(engine)
    yield {"session_factory": make_session_factory(engine), "fleet": SpyFleet(fleet_channel), "clock": Clock(NOW)}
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
    return await ctx["fleet"].get_daily_rate(vehicle_id)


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
