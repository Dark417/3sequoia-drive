import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from fleet_service.db import init_db, make_engine, make_session_factory
from fleet_service.models import Vehicle
from fleet_service.schema import schema


@pytest.fixture
async def ctx(tmp_path):
    engine: AsyncEngine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'fleet.db').as_posix()}")
    await init_db(engine)
    yield {"session_factory": make_session_factory(engine)}
    await engine.dispose()


async def run(ctx, query: str, **variables):
    result = await schema.execute(query, variable_values=variables, context_value=ctx)
    assert result.errors is None, result.errors
    return result.data


async def test_locations_ordered_by_code(ctx):
    codes = [l["code"] for l in (await run(ctx, "{ locations { code } }"))["locations"]]
    assert codes == ["AUS", "DAL", "DFW", "PLN"]


async def test_vehicles_all_ordered_by_id_with_location(ctx):
    vs = (await run(ctx, "{ vehicles { id location { code } } }"))["vehicles"]
    assert [int(v["id"]) for v in vs] == list(range(1, 21))
    assert all(v["location"]["code"] for v in vs)


async def test_filters_and_combination(ctx):
    q = "query($l: ID, $c: VehicleClass) { vehicles(locationId: $l, vehicleClass: $c) { id vehicleClass location { id } } }"
    by_loc = (await run(ctx, q, l="1"))["vehicles"]
    assert by_loc and all(v["location"]["id"] == "1" for v in by_loc)
    by_cls = (await run(ctx, q, c="SUV"))["vehicles"]
    assert by_cls and all(v["vehicleClass"] == "SUV" for v in by_cls)
    both = (await run(ctx, q, l="1", c="SUV"))["vehicles"]
    assert both == [v for v in by_cls if v["location"]["id"] == "1"]
    assert (await run(ctx, q, l="3", c="LUXURY"))["vehicles"] == []


async def test_vehicle_by_id_and_unknown_ids(ctx):
    q = "query($id: ID!) { vehicle(id: $id) { id make } }"
    assert (await run(ctx, q, id="1"))["vehicle"]["id"] == "1"
    for bad in ("999", "abc", "-1", ""):
        assert (await run(ctx, q, id=bad))["vehicle"] is None
    assert (await run(ctx, '{ vehicles(locationId: "abc") { id } }'))["vehicles"] == []
    assert (await run(ctx, '{ vehicles(locationId: "999") { id } }'))["vehicles"] == []


AVAIL = "query($p: DateTime, $r: DateTime) { vehicles(pickupAt: $p, returnAt: $r) { id } }"


async def test_availability_excludes_vehicles_with_overlapping_hold(ctx):
    from datetime import datetime, timezone

    from fleet_service.holds import create_hold

    t = lambda h: datetime(2030, 6, 1, h, tzinfo=timezone.utc)  # noqa: E731
    await create_hold(ctx["session_factory"], 2, t(10), t(14), "r1")
    ids = lambda d: {v["id"] for v in d["vehicles"]}  # noqa: E731
    overlapping = ids(await run(ctx, AVAIL, p="2030-06-01T17:00:00+05:00", r="2030-06-01T20:00:00Z"))
    assert "2" not in overlapping and "1" in overlapping and len(overlapping) == 19
    back_to_back = ids(await run(ctx, AVAIL, p="2030-06-01T14:00:00Z", r="2030-06-01T18:00:00Z"))
    assert "2" in back_to_back and len(back_to_back) == 20


@pytest.mark.parametrize(
    "variables",
    [{"p": "2030-06-01T10:00:00Z"}, {"r": "2030-06-01T10:00:00Z"},
     {"p": "2030-06-01T10:00:00Z", "r": "2030-06-01T10:00:00Z"},
     {"p": "2030-06-01T10:00:00Z", "r": "2030-06-01T09:00:00Z"}],
    ids=["pickup-only", "return-only", "equal", "reversed"],
)
async def test_invalid_dates(ctx, variables):
    result = await schema.execute(AVAIL, variable_values=variables, context_value=ctx)
    assert result.errors and result.errors[0].extensions["code"] == "INVALID_DATES"


async def test_naive_datetime_input_is_rejected(ctx):
    result = await schema.execute(AVAIL, variable_values={"p": "2030-06-01T10:00:00", "r": "2030-06-01T12:00:00Z"},
                                  context_value=ctx)
    assert result.errors and result.data is None


@pytest.mark.parametrize("args, expected", [
    ("minSeats: 7", [4, 6, 18, 20]),
    ("minSeats: 7, sort: PRICE_ASC", [18, 6, 20, 4]),
    ("minSeats: 7, sort: PRICE_DESC", [4, 20, 6, 18]),
    ("transmission: MANUAL", [11]),
    ("vehicleClass: LUXURY, transmission: AUTOMATIC, sort: PRICE_ASC", [10, 5]),
    ('locationId: "1", minSeats: 6, vehicleClass: SUV', [4]),
])
async def test_seats_transmission_and_sort(ctx, args, expected):
    """P6, F1.6; the ids are the ones of contracts/seed/fleet.json."""
    assert [int(v["id"]) for v in (await run(ctx, "{ vehicles(" + args + ") { id } }"))["vehicles"]] == expected


async def test_the_same_price_is_ordered_by_id_both_ways(ctx):
    async with ctx["session_factory"]() as session:
        await session.execute(update(Vehicle).where(Vehicle.id.in_([2, 9, 14])).values(daily_rate_cents=100))
        await session.commit()
    up = [int(v["id"]) for v in (await run(ctx, "{ vehicles(sort: PRICE_ASC) { id } }"))["vehicles"]]
    down = [int(v["id"]) for v in (await run(ctx, "{ vehicles(sort: PRICE_DESC) { id } }"))["vehicles"]]
    assert up[:3] == [2, 9, 14] and down[-3:] == [2, 9, 14]
