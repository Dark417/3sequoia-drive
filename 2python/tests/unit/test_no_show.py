"""P5-F5-T1: the grace period, the order of the writes, the job, with a fixed clock."""
import asyncio
from datetime import timedelta

import pytest
from test_booking_counter import PICK_UP, W1, code, staff  # noqa: F401
from test_booking_schema import CANCEL, CREATE, ctx, error_of, run  # noqa: F401

from booking_service import no_show
from booking_service.fleet_client import FleetUnreachableError
from booking_service.models import Reservation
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

    async def down(reservation_id, _timeout):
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

    async def hang(*_):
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


async def backlog(ctx, n: int) -> None:  # noqa: F811
    """`n` CONFIRMED reservations of long ago, straight into the table."""
    ctx["clock"].now = PICKUP_AT
    async with ctx["session_factory"]() as session:
        session.add_all(Reservation(
            id=f"late-{i}", confirmation_code=f"SQ-L{i:05}", vehicle_id="1", customer_id="1", pickup_at=PICKUP_AT - timedelta(days=99),
            return_at=PICKUP_AT - timedelta(days=98), status="CONFIRMED", days=1, daily_rate_cents=1, subtotal_cents=1, tax_cents=0,
            total_cents=1, created_at=PICKUP_AT) for i in range(n))
        await session.commit()


async def test_holds_are_released_side_by_side(ctx, staff, monkeypatch):  # noqa: F811
    await backlog(ctx, 2 * no_show.RELEASES_AT_ONCE)
    together = asyncio.Barrier(no_show.RELEASES_AT_ONCE)  # one at a time would wait here for ever

    async def release(_, timeout):
        assert timeout == no_show.RELEASE_TIMEOUT_SECONDS
        await together.wait()

    monkeypatch.setattr(ctx["fleet"], "release_hold", release)
    async with asyncio.timeout(10):
        assert (await run(staff, MARK))["markNoShows"] == 2 * no_show.RELEASES_AT_ONCE


async def test_a_call_stops_marking_in_time_and_the_next_one_goes_on(ctx, staff, monkeypatch):  # noqa: F811
    await backlog(ctx, 30)
    released = []

    async def slow(reservation_id, _):
        await asyncio.sleep(0.2)
        released.append(reservation_id)

    monkeypatch.setattr(ctx["fleet"], "release_hold", slow)
    monkeypatch.setattr(no_show, "MARK_SECONDS", 0.1)  # over while the first releases still run
    first = (await run(staff, MARK))["markNoShows"]
    assert 1 <= first <= no_show.RELEASES_AT_ONCE
    assert len(released) == first, "every hold of a marked reservation is released before the answer"
    total = first
    while more := (await run(staff, MARK))["markNoShows"]:
        total += more
    assert total == 30 and len(set(released)) == 30


async def test_what_is_marked_is_released_when_a_later_update_fails(ctx, staff, monkeypatch):  # noqa: F811
    await backlog(ctx, 3)
    sessions, opened, released = ctx["session_factory"], [], []

    def failing():
        opened.append(1)
        if len(opened) == 3:  # the read, the first UPDATE, then this one
            raise RuntimeError("database is locked")
        return sessions()

    async def release(reservation_id, _):
        await asyncio.sleep(0.05)
        released.append(reservation_id)

    monkeypatch.setattr(ctx["fleet"], "release_hold", release)
    with pytest.raises(RuntimeError, match="locked"):
        await no_show.mark_no_shows(failing, ctx["fleet"], PICKUP_AT, timedelta(0))
    assert len(released) == 1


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
