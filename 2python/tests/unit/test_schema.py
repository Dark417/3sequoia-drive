import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from fleet_service.db import init_db, make_engine, make_session_factory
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
