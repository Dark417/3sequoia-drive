"""P5-F5-T1: the grace period, the order of the writes, the job, with a fixed clock."""
import asyncio
import sqlite3
import time
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from test_booking_counter import PICK_UP, W1, code, staff  # noqa: F401
from test_booking_schema import CANCEL, CREATE, ctx, error_of, run  # noqa: F401

from booking_service import no_show
from booking_service.db import init_db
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
    job = asyncio.create_task(no_show.run_every_minute(None, None, None, lambda: None, None, stop))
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
    job = asyncio.create_task(no_show.run_every_minute(None, None, None, lambda: None, None, stop))
    async with asyncio.timeout(5):
        await began.wait()
        stop.set()
        go_on.set()
        await job
    assert finished == [1]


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
    async with ctx["session_factory"]() as session:
        await session.execute(text("CREATE TRIGGER fails BEFORE UPDATE ON reservations WHEN old.id = 'late-1' BEGIN SELECT RAISE(ABORT, 'disk'); END"))
        await session.commit()
    released = []

    async def release(reservation_id, _):
        await asyncio.sleep(0.05)
        released.append(reservation_id)

    monkeypatch.setattr(ctx["fleet"], "release_hold", release)
    with pytest.raises(IntegrityError, match="disk"):
        await no_show.mark_no_shows(ctx["session_factory"], ctx["fleet"], ctx["payments"], PICKUP_AT, timedelta(0))
    assert released == ["late-0"]


# --- review PR #12 (2026-12-15), finding 2: the limit covers the query and the waits for SQLite's lock ---

@pytest.mark.parametrize("held_from", ["BEGIN EXCLUSIVE", "BEGIN IMMEDIATE", "the first release"])
async def test_another_writer_does_not_stretch_the_call(ctx, staff, monkeypatch, held_from):  # noqa: F811
    await backlog(ctx, 20)
    other = sqlite3.connect(ctx["session_factory"].kw["bind"].url.database, isolation_level=None, check_same_thread=False)

    async def release(*_):
        if not other.in_transaction:
            other.execute("BEGIN IMMEDIATE")

    monkeypatch.setattr(ctx["fleet"], "release_hold", release)
    monkeypatch.setattr(no_show, "MARK_SECONDS", 0.4)
    if held_from.startswith("BEGIN"):
        other.execute(held_from)
    began = time.monotonic()
    marked = (await run(staff, MARK))["markNoShows"]
    assert time.monotonic() - began < 2, "SQLite's usual wait is 5 s"
    assert marked == 0 if held_from.startswith("BEGIN") else 1 <= marked < 20
    other.execute("ROLLBACK")
    other.close()
    async with ctx["session_factory"]() as session:
        assert await session.scalar(text("PRAGMA busy_timeout")) == 5000, "the pooled connection waits as usual again"
        assert await session.scalar(text("SELECT count(*) FROM reservations WHERE status = 'NO_SHOW'")) == marked


async def test_the_wait_for_a_pooled_connection_counts(ctx, staff, monkeypatch):  # noqa: F811  (review round 3, finding 2)
    await backlog(ctx, 3)
    usual = no_show.MARK_SECONDS
    monkeypatch.setattr(no_show, "MARK_SECONDS", 0.3)
    engine = ctx["session_factory"].kw["bind"]
    taken = [await engine.connect() for _ in range(engine.pool.size() + engine.pool._max_overflow)]
    began = time.monotonic()
    assert (await run(staff, MARK))["markNoShows"] == 0
    assert time.monotonic() - began < 2, "the pool's usual wait is 30 s"
    for conn in taken:
        await conn.close()
    monkeypatch.setattr(no_show, "MARK_SECONDS", usual)  # the 0.3 s budget was for the wait above, not for a slow CI runner
    assert (await run(staff, MARK))["markNoShows"] == 3


async def test_one_call_reads_a_bounded_number(ctx, staff, monkeypatch):  # noqa: F811
    await backlog(ctx, 3)
    monkeypatch.setattr(no_show, "MOST_AT_ONCE", 2)
    assert [(await run(staff, MARK))["markNoShows"] for _ in range(3)] == [2, 1, 0]


async def test_the_query_has_an_index_also_in_an_older_database(ctx):  # noqa: F811
    engine = ctx["session_factory"].kw["bind"]
    async with engine.begin() as conn:
        await conn.execute(text("DROP INDEX ix_reservations_status_pickup_at"))
    await init_db(engine)
    async with engine.connect() as conn:
        plan = (await conn.execute(text("EXPLAIN QUERY PLAN SELECT id FROM reservations WHERE status = 'CONFIRMED' AND pickup_at < '2030'"
                                        " ORDER BY pickup_at LIMIT 9"))).all()
    assert len(plan) == 1 and "ix_reservations_status_pickup_at (status=? AND pickup_at<?)" in plan[0][-1]


def test_the_grace_period_comes_from_the_environment(monkeypatch):
    monkeypatch.delenv("NO_SHOW_GRACE_HOURS", raising=False)
    assert no_show.load_grace() == timedelta(hours=24)
    for value, hours in (("0", 0), (" 48 ", 48), ("", 24)):
        monkeypatch.setenv("NO_SHOW_GRACE_HOURS", value)
        assert no_show.load_grace() == timedelta(hours=hours)
    for bad in ("-1", "1.5", "a day", "٢", "9999999"):
        monkeypatch.setenv("NO_SHOW_GRACE_HOURS", bad)
        with pytest.raises(RuntimeError, match="NO_SHOW_GRACE_HOURS"):
            no_show.load_grace()


async def test_a_request_expires_at_its_time_and_an_answer_after_it_is_refused(ctx, code):  # noqa: F811  (P9-F4-T3)
    async with ctx["session_factory"]() as session:
        await session.execute(text("UPDATE reservations SET status = 'PENDING', expires_at = :t, host_id = 'host'"),
                              {"t": (ctx["clock"].now + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S.000000")})
        await session.commit()
    job = no_show.expire_requests
    ctx["clock"].now += timedelta(minutes=59, seconds=59)
    assert await job(ctx["session_factory"], ctx["fleet"], ctx["payments"], ctx["clock"]()) == 0 and await status(ctx, code) == "PENDING"
    ctx["clock"].now += timedelta(seconds=1)
    host = {**ctx, "customer_id": "host"}
    assert await error_of(host, "mutation($c: String!) { acceptReservation(confirmationCode: $c) { status } }", c=code) == "CANNOT_ACCEPT", (
        "the time decides, not the job")
    assert await job(ctx["session_factory"], ctx["fleet"], ctx["payments"], ctx["clock"]()) == 1 and await status(ctx, code) == "EXPIRED"
    assert await job(ctx["session_factory"], ctx["fleet"], ctx["payments"], ctx["clock"]()) == 0 and len(ctx["fleet"].released) == 1


@pytest.mark.parametrize("operation, before, limit, error", [
    ("acceptReservation", "PENDING", "expires_at", "CANNOT_ACCEPT"),
    ("declineReservation", "PENDING", "expires_at", "CANNOT_ACCEPT"),
    ("hostCancelReservation", "CONFIRMED", "pickup_at", "CANNOT_CANCEL"),
])
async def test_a_host_answer_that_waited_for_the_write_lock_reads_the_time_after_it(ctx, code, operation, before, limit, error):  # noqa: F811
    """PR #15 round 4, finding 1: the time passes `limit` while the answer waits for the write lock; the time after the wait decides."""
    at = ctx["clock"].now + timedelta(hours=1)
    async with ctx["session_factory"]() as session:
        await session.execute(text(f"UPDATE reservations SET status = :s, {limit} = :t, host_id = 'host'"),
                              {"s": before, "t": at.strftime("%Y-%m-%d %H:%M:%S.000000")})
        await session.commit()
    ctx["clock"].now = at - timedelta(seconds=1)
    other = sqlite3.connect(ctx["session_factory"].kw["bind"].url.database, isolation_level=None, check_same_thread=False)
    other.execute("BEGIN IMMEDIATE")

    def time_passes_then_let_go():
        ctx["clock"].now = at
        other.execute("ROLLBACK")

    asyncio.get_running_loop().call_later(0.3, time_passes_then_let_go)  # sooner than SQLite gives up (5 s)
    host = {**ctx, "customer_id": "host"}
    try:
        assert await error_of(host, f"mutation($c: String!) {{ {operation}(confirmationCode: $c) {{ status }} }}", c=code) == error
    finally:
        other.close()
    assert await status(ctx, code) == before
