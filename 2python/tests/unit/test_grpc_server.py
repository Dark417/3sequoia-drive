import asyncio
import sqlite3
from datetime import datetime, timezone

import grpc
import pytest

from fleet_service import catalogue
from fleet_service.db import init_db, make_engine, make_session_factory
from fleet_service.grpc_server import start_grpc_server
from fleet_service.schema import schema
from sequoia_proto.fleet.v1 import fleet_pb2, fleet_pb2_grpc

START, END = "2030-06-01T10:00:00Z", "2030-06-04T10:00:00Z"


def hold(vehicle_id="1", start=START, end=END, reservation_id="r1"):
    return fleet_pb2.CreateHoldRequest(vehicle_id=vehicle_id, start_at=start, end_at=end, reservation_id=reservation_id)


async def code_of(call) -> grpc.StatusCode:
    with pytest.raises(grpc.aio.AioRpcError) as exc:
        await call
    return exc.value.code()


async def test_get_vehicle(stub):
    reply = await stub.GetVehicle(fleet_pb2.GetVehicleRequest(vehicle_id="1"))
    assert reply.vehicle_id == "1"
    assert reply.daily_rate_cents > 0


async def test_get_vehicle_answers_the_rate_graphql_shows(tmp_path):
    """P6, card D3: one function for the price. Vehicle 3 and 4 are the SUVs of location 1."""
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'rates.db').as_posix()}")
    await init_db(engine)
    sf = make_session_factory(engine)
    server, port = await start_grpc_server(sf, 0)

    async def both(vehicle_id: str) -> tuple[int, int]:
        shown = await schema.execute('{ vehicle(id: "%s") { dailyRateCents } }' % vehicle_id, context_value={"session_factory": sf})
        reply = await fleet_pb2_grpc.FleetServiceStub(channel).GetVehicle(fleet_pb2.GetVehicleRequest(vehicle_id=vehicle_id))
        return shown.data["vehicle"]["dailyRateCents"], reply.daily_rate_cents

    async with grpc.aio.insecure_channel(f"localhost:{port}") as channel:
        await catalogue.set_rate(sf, "1", "SUV", 7000)
        assert [await both(v) for v in ("3", "4", "2", "9")] == [(7000, 7000), (7000, 7000), (5200, 5200), (7200, 7200)]
        await catalogue.set_rate(sf, "1", "SUV", 7100)
        assert await both("4") == (7100, 7100)
        assert await catalogue.clear_rate(sf, "1", "SUV") is True and await catalogue.clear_rate(sf, "1", "SUV") is False
        assert await both("4") == (11500, 11500)
    await server.stop(None)
    await engine.dispose()


async def test_get_vehicle_missing_or_malformed(stub):
    assert await code_of(stub.GetVehicle(fleet_pb2.GetVehicleRequest(vehicle_id="999999"))) == grpc.StatusCode.NOT_FOUND
    assert await code_of(stub.GetVehicle(fleet_pb2.GetVehicleRequest(vehicle_id="abc"))) == grpc.StatusCode.INVALID_ARGUMENT


async def test_create_hold_ok_then_overlap_and_retry(stub):
    await stub.CreateHold(hold())
    await stub.CreateHold(hold())  # same reservation_id, same arguments: idempotent
    assert await code_of(stub.CreateHold(hold(reservation_id="r2"))) == grpc.StatusCode.ALREADY_EXISTS
    await stub.CreateHold(hold(start=END, end="2030-06-05T10:00:00Z", reservation_id="r3"))  # back-to-back is fine


async def test_create_hold_unknown_vehicle(stub):
    assert await code_of(stub.CreateHold(hold(vehicle_id="999999"))) == grpc.StatusCode.NOT_FOUND


@pytest.mark.parametrize(
    "request_",
    [
        hold(start="not a time"),
        hold(end="2030-06-04T10:00:00"),  # no offset
        hold(start=END, end=START),
        hold(start=START, end=START),
        hold(vehicle_id="x"),
        hold(reservation_id=""),
    ],
    ids=["bad-time", "no-offset", "end-before-start", "empty-window", "bad-id", "no-reservation-id"],
)
async def test_create_hold_invalid_argument(stub, request_):
    assert await code_of(stub.CreateHold(request_)) == grpc.StatusCode.INVALID_ARGUMENT


async def test_release_hold_twice_and_frees_the_window(stub):
    await stub.CreateHold(hold())
    await stub.ReleaseHold(fleet_pb2.ReleaseHoldRequest(reservation_id="r1"))
    await stub.ReleaseHold(fleet_pb2.ReleaseHoldRequest(reservation_id="r1"))
    await stub.ReleaseHold(fleet_pb2.ReleaseHoldRequest(reservation_id="never-existed"))
    await stub.CreateHold(hold(reservation_id="r2"))


# --- P6: by class. Location 1 has two SUVs: 3 (6800) and 4 (11500). ---

def class_hold(reservation_id="c1", **change):
    return fleet_pb2.CreateClassHoldRequest(**{"location_id": "1", "vehicle_class": "SUV", "start_at": START, "end_at": END,
                                               "reservation_id": reservation_id, **change})


async def test_create_class_hold_picks_retries_and_sells_out(stub):
    offer = await stub.GetClassOffer(fleet_pb2.GetClassOfferRequest(location_id="1", vehicle_class="SUV", start_at=START, end_at=END))
    assert (offer.vehicle_id, offer.daily_rate_cents) == ("3", 6800)
    for _ in range(2):  # the second is a retry of a call whose answer was lost
        held = await stub.CreateClassHold(class_hold())
        assert (held.vehicle_id, held.daily_rate_cents) == ("3", 6800)
    second = await stub.CreateClassHold(class_hold("c2"))
    assert (second.vehicle_id, second.daily_rate_cents) == ("4", 6800), "the rate of the class, not of vehicle 4"
    assert await code_of(stub.CreateClassHold(class_hold("c3"))) == grpc.StatusCode.NOT_FOUND
    assert await code_of(stub.CreateClassHold(class_hold("c1", end_at="2030-06-05T10:00:00Z"))) == grpc.StatusCode.ALREADY_EXISTS
    await stub.ReleaseHold(fleet_pb2.ReleaseHoldRequest(reservation_id="c1"))
    assert (await stub.CreateClassHold(class_hold("c3"))).vehicle_id == "3"


async def test_a_retried_class_hold_answers_the_price_of_the_first_answer(tmp_path):
    """Review PR #13 round 2, finding 4 (card PR13-4 = A): the rate and fee are stored with the hold; a hold from before has none."""
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'retry.db').as_posix()}")
    await init_db(engine)
    sf = make_session_factory(engine)
    server, port = await start_grpc_server(sf, 0)
    async with grpc.aio.insecure_channel(f"localhost:{port}") as channel:
        stub = fleet_pb2_grpc.FleetServiceStub(channel)
        first = await stub.CreateClassHold(class_hold())
        assert (first.vehicle_id, first.daily_rate_cents) == ("3", 6800)
        await catalogue.set_rate(sf, "1", "SUV", 7000)
        again = await stub.CreateClassHold(class_hold())
        assert (again.vehicle_id, again.daily_rate_cents, again.airport_fee_cents) == ("3", 6800, first.airport_fee_cents)
        for vehicle_id in ("3", "4"):
            await catalogue.set_retired(sf, vehicle_id, datetime(2030, 1, 1, tzinfo=timezone.utc))
        assert (await stub.CreateClassHold(class_hold())).daily_rate_cents == 6800, "not 0 when the class has no vehicle in use"
        await catalogue.set_retired(sf, "4", None)
        writer = sqlite3.connect(tmp_path / "retry.db", isolation_level=None)
        writer.execute("UPDATE vehicle_holds SET daily_rate_cents = NULL, airport_fee_cents = NULL")  # a hold from before PR13-4
        writer.close()
        assert (await stub.CreateClassHold(class_hold())).daily_rate_cents == 7000, "worked out as before"
    await server.stop(0)
    await engine.dispose()


@pytest.mark.parametrize("change", [
    {"location_id": "abc"}, {"vehicle_class": "SPACESHIP"}, {"vehicle_class": ""}, {"start_at": "soon"}, {"end_at": START}, {"reservation_id": ""},
])
async def test_malformed_class_requests(stub, change):
    assert await code_of(stub.CreateClassHold(class_hold(**change))) == grpc.StatusCode.INVALID_ARGUMENT


async def test_nothing_free_for_an_unknown_location_or_class(stub):
    assert await code_of(stub.CreateClassHold(class_hold(location_id="999"))) == grpc.StatusCode.NOT_FOUND
    assert await code_of(stub.CreateClassHold(class_hold(location_id="3", vehicle_class="LUXURY"))) == grpc.StatusCode.NOT_FOUND


@pytest.mark.parametrize("of_class", [False, True], ids=["CreateHold", "CreateClassHold"])
async def test_a_hold_whose_caller_gave_up_is_never_written(tmp_path, of_class):
    """Review PR #12 round 5, finding 2: the caller's deadline passes while the hold waits for the write lock; its ReleaseHold may go first."""
    file = tmp_path / "late.db"
    engine = make_engine(f"sqlite+aiosqlite:///{file.as_posix()}")
    await init_db(engine)
    server, port = await start_grpc_server(make_session_factory(engine), 0)
    writer = sqlite3.connect(file, isolation_level=None)
    async with grpc.aio.insecure_channel(f"localhost:{port}") as channel:
        stub = fleet_pb2_grpc.FleetServiceStub(channel)
        writer.execute("BEGIN IMMEDIATE")
        call = stub.CreateClassHold(class_hold("late"), timeout=0.3) if of_class else stub.CreateHold(hold(reservation_id="late"), timeout=0.3)
        assert await code_of(call) == grpc.StatusCode.DEADLINE_EXCEEDED
        writer.execute("ROLLBACK")
        await asyncio.sleep(1)  # the wait for the lock polls; by now it has it
        assert writer.execute("SELECT count(*) FROM vehicle_holds").fetchone() == (0,)
        await stub.CreateHold(hold(reservation_id="next"), timeout=2)  # and the lock is free again
    writer.close()
    await server.stop(0)
    await engine.dispose()
