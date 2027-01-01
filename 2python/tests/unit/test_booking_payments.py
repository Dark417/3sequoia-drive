"""P7-F5-T3 and T5: booking and payment agree in the end, wherever a call gets lost. Real fleet, real ledger."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text

from booking_service import changes, counter, orphans, pending
from booking_service import schema as booking_schema
from booking_service.fleet_client import FleetUnreachableError
from booking_service.models import Reservation
from booking_service.payment_client import PaymentClient, PaymentError, PaymentUnreachableError
from test_booking_schema import CANCEL, CREATE, NOW, ctx, error_of, run  # noqa: F401  ctx is a fixture

P, R = "2030-06-01T10:00:00Z", "2030-06-03T10:00:00Z"
PAY = "mutation($v: ID!, $p: DateTime!, $r: DateTime!, $m: PaymentMethod) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r, paymentMethod: $m) { confirmationCode } }"
CHANGE = "mutation($c: String!, $p: DateTime!, $r: DateTime!) { changeReservationDates(confirmationCode: $c, pickupAt: $p, returnAt: $r) { totalCents } }"
NEW = {"p": "2030-06-05T10:00:00Z", "r": "2030-06-09T10:00:00Z"}
SHOWN = "{ reservations { status paymentPending payments { kind amountCents } } }"
LONG_AFTER = datetime.now(timezone.utc) + timedelta(days=1)


class Payments(PaymentClient):
    """The real client; `down` names the calls that do not arrive, `lost` those that are written and lose their answer."""

    def __init__(self, real: PaymentClient):
        self._stub, self.down, self.lost = real._stub, set(), set()

    async def _ask(self, call, request, timeout):
        if call in self.down:
            raise PaymentUnreachableError(f"{call} failed: UNAVAILABLE")
        answer = await super()._ask(call, request, timeout)
        if call in self.lost:
            raise PaymentUnreachableError(f"{call} failed: DEADLINE_EXCEEDED")
        return answer


EVERYTHING = {"Authorize", "Capture", "Void", "ListEntries", "ListOpenAuthorizations"}


@pytest.fixture
def bank(ctx):  # noqa: F811
    ctx["payments"] = Payments(ctx["payments"])
    return ctx["payments"]


async def open_keys(bank) -> list[str]:
    return [key for key, _ in (await bank.open_authorizations(LONG_AFTER, ""))[0]]


async def row_of(ctx) -> Reservation | None:  # noqa: F811
    async with ctx["session_factory"]() as session:
        return await session.scalar(select(Reservation))


async def book(ctx) -> Reservation:  # noqa: F811
    await run(ctx, CREATE, v="1", p=P, r=R)
    return await row_of(ctx)


async def shown(ctx) -> tuple[str, bool, list]:  # noqa: F811
    r = (await run(ctx, SHOWN))["reservations"][0]
    return r["status"], r["paymentPending"], None if r["payments"] is None else [(p["kind"], p["amountCents"]) for p in r["payments"]]


async def settle_all(ctx) -> int:  # noqa: F811
    return await pending.settle_all(ctx["session_factory"], ctx["fleet"], ctx["payments"])


async def hand_over_and_return(ctx, row: Reservation, late: timedelta = timedelta(0)) -> Reservation:  # noqa: F811
    sessions = ctx["session_factory"]
    await counter.pick_up(sessions, row.confirmation_code, 1, 8, row.pickup_at)
    return await pending.settle(sessions, ctx["fleet"], ctx["payments"], await counter.return_vehicle(sessions, row.confirmation_code, 2, 8, row.return_at + late))


# --- booking ------------------------------------------------------------------------------
@pytest.mark.parametrize("card, code", [("TEST_DECLINED", "PAYMENT_DECLINED"), ("TEST_TIMEOUT", "PAYMENT_TIMEOUT")])
async def test_a_card_that_fails_leaves_nothing(ctx, bank, monkeypatch, card, code):  # noqa: F811
    monkeypatch.setattr(changes, "AUTHORIZE_SECONDS", 0.2)
    assert await error_of(ctx, PAY, v="1", p=P, r=R, m=card) == code
    assert await row_of(ctx) is None and await open_keys(bank) == [] and len(ctx["fleet"].released) == 1


@pytest.mark.parametrize("how", ["down", "lost"])
async def test_no_answer_from_payment_books_nothing(ctx, bank, how):  # noqa: F811
    getattr(bank, how).update({"Authorize"} if how == "lost" else EVERYTHING)
    assert await error_of(ctx, CREATE, v="1", p=P, r=R) == "PAYMENT_TIMEOUT"
    bank.down.clear()
    assert await row_of(ctx) is None and await open_keys(bank) == [] and len(ctx["fleet"].released) == 1


async def test_a_row_that_is_not_written_gives_the_authorization_back(ctx, bank, monkeypatch):  # noqa: F811
    monkeypatch.setattr(booking_schema, "CREATE_SECONDS", 0)
    await error_of(ctx, CREATE, v="1", p=P, r=R)
    assert await row_of(ctx) is None and await open_keys(bank) == [] and len(ctx["fleet"].released) == 1


# --- cancel, no-show, return --------------------------------------------------------------
async def test_a_cancel_while_payment_is_down_is_settled_later(ctx, bank):  # noqa: F811
    row = await book(ctx)
    bank.down |= EVERYTHING
    assert (await run(ctx, CANCEL, c=row.confirmation_code))["cancelReservation"]["status"] == "CANCELLED"
    assert await shown(ctx) == ("CANCELLED", True, None)
    assert await settle_all(ctx) == 0
    bank.down.clear()
    assert await settle_all(ctx) == 1 and await settle_all(ctx) == 0
    assert await shown(ctx) == ("CANCELLED", False, [("AUTHORIZED", row.total_cents), ("VOIDED", row.total_cents)])


@pytest.mark.parametrize("how", ["down", "lost"])
async def test_a_return_while_payment_is_down_takes_the_money_once_later(ctx, bank, how):  # noqa: F811
    row = await book(ctx)
    getattr(bank, how).add("Capture")
    back = await hand_over_and_return(ctx, row, timedelta(hours=3))
    assert (back.status, back.payment_pending, back.final_total_cents - row.total_cents) == ("COMPLETED", True, 2100)
    getattr(bank, how).clear()
    assert await settle_all(ctx) == 1
    assert await shown(ctx) == ("COMPLETED", False, [("AUTHORIZED", row.total_cents), ("CAPTURED", row.total_cents), ("CHARGED", 2100)])


async def test_a_no_show_waits_for_payment_also_when_fleet_fails(ctx, bank, monkeypatch):  # noqa: F811
    """What mark_no_shows started is done when it answers; the failed release must not leave the Void running behind it."""
    from booking_service.no_show import mark_no_shows
    await book(ctx)
    ask = bank._ask

    async def slow(*args):
        await asyncio.sleep(0.2)
        return await ask(*args)

    async def down(*_):
        raise FleetUnreachableError("ReleaseHold failed: UNAVAILABLE")
    monkeypatch.setattr(bank, "_ask", slow)
    monkeypatch.setattr(ctx["fleet"], "release_hold", down)
    assert await mark_no_shows(ctx["session_factory"], ctx["fleet"], bank, datetime(2030, 7, 1, tzinfo=timezone.utc), timedelta(hours=24)) == 1
    row = await row_of(ctx)
    assert (row.status, row.payment_pending) == ("NO_SHOW", False)


async def test_a_no_show_gives_the_authorization_back(ctx, bank):  # noqa: F811
    from booking_service.no_show import mark_no_shows

    row = await book(ctx)
    assert await mark_no_shows(ctx["session_factory"], ctx["fleet"], bank, row.pickup_at + timedelta(days=2), timedelta(days=1)) == 1
    assert await shown(ctx) == ("NO_SHOW", False, [("AUTHORIZED", row.total_cents), ("VOIDED", row.total_cents)])


async def test_a_reservation_from_before_p7_is_charged_at_the_return_and_nothing_else(ctx, bank):  # noqa: F811
    await book(ctx)
    async with ctx["session_factory"]() as session:
        await session.execute(text("UPDATE reservations SET id = 'old', hold_key = id, authorization_key = NULL, payment_method = NULL"))
        await session.execute(text("DELETE FROM reservation_line_items"))
        await session.commit()
    row = await row_of(ctx)
    await run(ctx, CHANGE, c=row.confirmation_code, **NEW)
    assert await shown(ctx) == ("CONFIRMED", False, [])
    done = await hand_over_and_return(ctx, await row_of(ctx))
    assert await shown(ctx) == ("COMPLETED", False, [("CHARGED", done.total_cents)])


# --- other dates ---------------------------------------------------------------------------
async def test_other_dates_get_an_authorization_of_their_own_first(ctx, bank):  # noqa: F811
    row = await book(ctx)
    new = (await run(ctx, CHANGE, c=row.confirmation_code, **NEW))["changeReservationDates"]["totalCents"]
    assert await shown(ctx) == ("CONFIRMED", False, [("AUTHORIZED", row.total_cents), ("AUTHORIZED", new), ("VOIDED", row.total_cents)])
    assert await open_keys(bank) == [(await row_of(ctx)).authorization_key]


@pytest.mark.parametrize("how", ["down", "lost"])
async def test_a_change_without_an_answer_from_payment_changes_nothing(ctx, bank, how):  # noqa: F811
    row = await book(ctx)
    getattr(bank, how).add("Authorize")
    assert await error_of(ctx, CHANGE, c=row.confirmation_code, **NEW) == "PAYMENT_TIMEOUT"
    now = await row_of(ctx)
    assert (now.pickup_at, now.hold, now.total_cents) == (row.pickup_at, row.hold, row.total_cents)
    assert await open_keys(bank) == [row.authorization_key] and len(ctx["fleet"].released) == 1


async def test_a_change_that_loses_gives_its_own_authorization_back(ctx, bank):  # noqa: F811
    row = await book(ctx)
    real = bank.authorize

    async def cancelled_meanwhile(*args):
        await real(*args)
        bank.authorize = real
        await run(ctx, CANCEL, c=row.confirmation_code)

    bank.authorize = cancelled_meanwhile
    assert await error_of(ctx, CHANGE, c=row.confirmation_code, **NEW) == "CANNOT_CHANGE"
    assert await open_keys(bank) == [] and (await shown(ctx))[:2] == ("CANCELLED", False)


# --- the hourly clean-up --------------------------------------------------------------------
async def test_open_authorizations_nobody_relies_on_are_given_back(ctx, bank):  # noqa: F811
    row = await book(ctx)
    bank.down.add("Void")  # the old authorization of a change stays
    await run(ctx, CHANGE, c=row.confirmation_code, **NEW)
    kept = (await row_of(ctx)).authorization_key
    await bank.authorize("gone:auth:1", "gone", 100, "TEST_APPROVED")  # booking stopped before it wrote the row
    assert len(await open_keys(bank)) == 3
    bank.down.clear()
    sessions = ctx["session_factory"]
    assert await orphans.void_orphans(sessions, bank, datetime.now(timezone.utc)) == 0, "too young"
    assert await orphans.void_orphans(sessions, bank, LONG_AFTER) == 2
    assert await open_keys(bank) == [kept]
    bank.down.add("Capture")
    await hand_over_and_return(ctx, await row_of(ctx))
    assert await orphans.void_orphans(sessions, bank, LONG_AFTER) == 0, "returned, and the capture is still to come"
    bank.down.clear()
    assert await settle_all(ctx) == 1


async def test_the_next_round_goes_on_where_the_last_one_stopped(ctx, bank, monkeypatch):  # noqa: F811
    """PR #14 round 7: authorizations in use at the start of the list must not use up every round."""
    from payment_service import ledger
    monkeypatch.setattr(ledger, "PER_PAGE", 2)
    await run(ctx, CREATE, v="1", p=P, r=R)
    await run(ctx, CREATE, v="2", p=P, r=R)  # the first page: both in use
    await bank.authorize("gone:auth:1", "gone", 100, "TEST_APPROVED")  # the second page: an orphan
    real, stop = bank.open_authorizations, asyncio.Event()

    async def a_page_a_round(*args):  # the budget of a round lasts one full page
        found, page = await real(*args)
        if page:
            stop.set()
        return found, page

    bank.open_authorizations = a_page_a_round
    sessions, place = ctx["session_factory"], orphans.Page()
    assert await orphans.void_orphans(sessions, bank, LONG_AFTER, stop, place) == 0
    stop.clear()
    assert await orphans.void_orphans(sessions, bank, LONG_AFTER, stop, place) == 1, "the second page, not the first again"
    assert len(await open_keys(bank)) == 2 and place.token == "", "after the end: the start again"


async def test_a_long_payment_history_is_shown_whole(ctx, bank, monkeypatch):  # noqa: F811
    """Review of merged PR #14, finding 1 (card PR14-R8-1 = A): booking reads every page of ListEntries."""
    from payment_service import ledger
    monkeypatch.setattr(ledger, "PER_PAGE", 2)
    row = await book(ctx)
    for last in (5, 6):  # each change: AUTHORIZE, then VOID of the one before
        await run(ctx, CHANGE, c=row.confirmation_code, p=P, r=f"2030-06-0{last}T10:00:00Z")
    assert [kind for kind, _ in (await shown(ctx))[2]] == ["AUTHORIZED", "AUTHORIZED", "VOIDED", "AUTHORIZED", "VOIDED"]


async def test_an_unexpected_answer_is_no_business_error(ctx, bank):  # noqa: F811
    async def broken(*_):
        raise PaymentError("Authorize failed: INTERNAL")

    bank.authorize = broken
    assert await error_of(ctx, CREATE, v="1", p=P, r=R) is None
    assert await row_of(ctx) is None and len(ctx["fleet"].released) == 1
