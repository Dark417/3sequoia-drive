"""P5-F5-T1: the grace period, the order of the writes, the job, with a fixed clock."""
import asyncio
from datetime import timedelta

import pytest
from test_booking_counter import PICK_UP, W1, code, staff  # noqa: F401
from test_booking_schema import CANCEL, CREATE, ctx, error_of, run  # noqa: F401

from booking_service import no_show
from booking_service.fleet_client import FleetUnreachableError
from sequoia_common.scalars import parse_datetime

MARK = "mutation { markNoShows }"
STATUS = "query($c: String!) { reservation(confirmationCode: $c) { id status } }"
PICKUP_AT = parse_datetime(W1["p"])


@pytest.fixture(autouse=True)
def default_grace(ctx, staff):  # noqa: F811
    ctx["no_show_grace"] = staff["no_show_grace"] = timedelta(hours=24)


async def status(ctx, code) -> str:  # noqa: F811
    return (await run(ctx, STATUS, c=code))["reservation"]["status"]


async def test_only_after_the_grace_period(ctx, staff, code):  # noqa: F811
    ctx["clock"].now = PICKUP_AT + timedelta(hours=24)
    assert (await run(staff, MARK))["markNoShows"] == 0 and await status(ctx, code) == "CONFIRMED"
    ctx["clock"].now += timedelta(seconds=1)
    assert (await run(staff, MARK))["markNoShows"] == 1 and await status(ctx, code) == "NO_SHOW"
    assert (await run(staff, MARK))["markNoShows"] == 0
    assert len(ctx["fleet"].released) == 1
    ctx["clock"].now = PICKUP_AT - timedelta(days=1)
    assert (await run(ctx, CREATE, v="1", **W1))["createReservation"]["status"] == "CONFIRMED"  # free again


async def test_a_grace_of_zero(ctx, staff, code):  # noqa: F811
    staff["no_show_grace"] = timedelta(0)
    ctx["clock"].now = PICKUP_AT
    assert (await run(staff, MARK))["markNoShows"] == 0
    ctx["clock"].now += timedelta(seconds=1)
    assert (await run(staff, MARK))["markNoShows"] == 1


async def test_other_statuses_are_left_alone(ctx, staff, code):  # noqa: F811
    gone = (await run(ctx, CREATE, v="2", **W1))["createReservation"]["confirmationCode"]
    await run(ctx, CANCEL, c=gone)
    await run(staff, PICK_UP, c=code, o=1, f=1)
    ctx["clock"].now = PICKUP_AT + timedelta(days=9)
    assert (await run(staff, MARK))["markNoShows"] == 0
    assert (await status(ctx, code), await status(ctx, gone)) == ("ACTIVE", "CANCELLED")


async def test_a_failed_release_is_an_error_line_and_is_not_retried(ctx, staff, code, monkeypatch, caplog):  # noqa: F811
    seen = []

    async def down(reservation_id):
        seen.append(await status(ctx, code))
        raise FleetUnreachableError("ReleaseHold failed: UNAVAILABLE")

    monkeypatch.setattr(ctx["fleet"], "release_hold", down)
    ctx["clock"].now = PICKUP_AT + timedelta(days=2)
    assert (await run(staff, MARK))["markNoShows"] == 1
    assert seen == ["NO_SHOW"], "the status is committed before the hold is released"
    assert [r.levelname for r in caplog.records if "ReleaseHold failed for no-show" in r.getMessage()] == ["ERROR"]
    assert (await run(staff, MARK))["markNoShows"] == 0


async def test_staff_only(ctx):  # noqa: F811
    assert await error_of(ctx, MARK) == "FORBIDDEN"
    assert await error_of({**ctx, "customer_id": None}, MARK) == "UNAUTHENTICATED"


async def test_the_job_survives_a_failed_round(monkeypatch):
    rounds = []

    async def mark(*_):
        rounds.append(1)
        if len(rounds) == 1:
            raise RuntimeError("database is locked")
        return 1

    monkeypatch.setattr(no_show, "EVERY_SECONDS", 0.001)
    monkeypatch.setattr(no_show, "mark_no_shows", mark)
    stop = asyncio.Event()
    job = asyncio.create_task(no_show.run_every_minute(None, None, lambda: None, None, stop))
    async with asyncio.timeout(5):
        while len(rounds) < 3:
            await asyncio.sleep(0.001)
        stop.set()
        await job


async def test_a_stop_lets_the_round_in_progress_finish(monkeypatch):
    began, go_on, finished = asyncio.Event(), asyncio.Event(), []

    async def mark(*_):
        began.set()
        await go_on.wait()
        finished.append(1)
        return 0

    monkeypatch.setattr(no_show, "EVERY_SECONDS", 0.001)
    monkeypatch.setattr(no_show, "mark_no_shows", mark)
    stop = asyncio.Event()
    job = asyncio.create_task(no_show.run_every_minute(None, None, lambda: None, None, stop))
    async with asyncio.timeout(5):
        await began.wait()
        stop.set()
        go_on.set()
        await job
    assert finished == [1]


async def test_a_release_cut_off_by_the_stop_is_an_error_line(ctx, staff, code, monkeypatch, caplog):  # noqa: F811
    releasing = asyncio.Event()

    async def hang(_):
        releasing.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(ctx["fleet"], "release_hold", hang)
    now = PICKUP_AT + timedelta(days=2)
    task = asyncio.create_task(no_show.mark_no_shows(ctx["session_factory"], ctx["fleet"], now, timedelta(hours=24)))
    await releasing.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert [r.levelname for r in caplog.records if "ReleaseHold failed for no-show" in r.getMessage()] == ["ERROR"]


def test_the_grace_period_comes_from_the_environment(monkeypatch):
    monkeypatch.delenv("NO_SHOW_GRACE_HOURS", raising=False)
    assert no_show.load_grace() == timedelta(hours=24)
    for text, hours in (("0", 0), (" 48 ", 48), ("", 24)):
        monkeypatch.setenv("NO_SHOW_GRACE_HOURS", text)
        assert no_show.load_grace() == timedelta(hours=hours)
    for bad in ("-1", "1.5", "a day", "٢", "9999999"):
        monkeypatch.setenv("NO_SHOW_GRACE_HOURS", bad)
        with pytest.raises(RuntimeError, match="NO_SHOW_GRACE_HOURS"):
            no_show.load_grace()
