"""P7-F5-T1: the ledger over gRPC. The rules a client can see are in tests/acceptance/P7/test_ledger_grpc.py; here are the ones that
need another clock, a full page or a shorter bank."""
import asyncio
from datetime import datetime, timedelta, timezone

import grpc
import pytest

from payment_service import ledger
from payment_service.db import init_db, make_engine, make_session_factory
from payment_service.grpc_server import start_grpc_server
from sequoia_proto.payment.v1 import payment_pb2 as pb
from sequoia_proto.payment.v1 import payment_pb2_grpc

NOW = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)


@pytest.fixture
async def bank(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'p.db').as_posix()}")
    await init_db(engine)
    now = [NOW]
    server, port = await start_grpc_server(make_session_factory(engine), clock=lambda: now[0], timeout_card_seconds=0.3)
    async with grpc.aio.insecure_channel(f"localhost:{port}") as channel:
        stub = payment_pb2_grpc.PaymentServiceStub(channel)
        stub.now = now
        yield stub
    await server.stop(None)
    await engine.dispose()


def auth(key: str, card=pb.TEST_APPROVED, cents: int = 100, rid: str = "r") -> pb.AuthorizeRequest:
    return pb.AuthorizeRequest(idempotency_key=key, reservation_id=rid, amount_cents=cents, card=card)


async def rows(bank, rid: str = "r") -> list[tuple]:
    return [(e.key, e.kind, e.amount_cents, e.created_at) for e in (await bank.ListEntries(pb.ListEntriesRequest(reservation_id=rid))).entries]


async def refused(call) -> grpc.StatusCode:
    with pytest.raises(grpc.aio.AioRpcError) as e:
        await call
    return e.value.code()


async def test_a_replay_keeps_the_first_time(bank):
    await bank.Authorize(auth("a"))
    bank.now[0] += timedelta(days=1)
    assert (await bank.Authorize(auth("a"))).approved
    assert await rows(bank) == [("a", pb.AUTHORIZE, 100, "2030-01-01T12:00:00Z")]


async def test_the_timeout_card_comes_after_the_void(bank):
    late = asyncio.ensure_future(bank.Authorize(auth("a", pb.TEST_TIMEOUT)))
    await asyncio.sleep(0.1)
    await bank.Void(pb.VoidRequest(authorization_key="a", reservation_id="r"))
    assert await refused(late) == grpc.StatusCode.FAILED_PRECONDITION
    assert await rows(bank) == []
    assert (await bank.Authorize(auth("b", pb.TEST_TIMEOUT))).approved, "without a void it is approved in the end"


async def test_a_key_of_another_reservation_or_kind(bank):
    await bank.Authorize(auth("a"))
    await bank.Capture(pb.CaptureRequest(idempotency_key="c", reservation_id="r", authorization_key="a", amount_cents=150))
    exists = grpc.StatusCode.ALREADY_EXISTS
    assert await refused(bank.Void(pb.VoidRequest(authorization_key="a", reservation_id="other"))) == exists
    assert await refused(bank.Void(pb.VoidRequest(authorization_key="c", reservation_id="r"))) == exists
    assert await refused(bank.Authorize(auth("c"))) == exists
    assert await refused(bank.Capture(pb.CaptureRequest(idempotency_key="a", reservation_id="r", amount_cents=100))) == exists
    assert await refused(bank.Capture(pb.CaptureRequest(idempotency_key="c", reservation_id="r", amount_cents=150))) == exists
    assert len(await rows(bank)) == 3


async def test_a_capture_without_an_authorization_claims_its_key(bank):
    """PR #14 round 3 finding 1: such a Capture writes only "<key>:charge", and the key itself is used all the same."""
    await bank.Capture(pb.CaptureRequest(idempotency_key="k", reservation_id="r", amount_cents=150))
    exists = grpc.StatusCode.ALREADY_EXISTS
    assert await refused(bank.Authorize(auth("k", rid="other"))) == exists
    assert await refused(bank.Authorize(auth("k"))) == exists
    assert await refused(bank.Void(pb.VoidRequest(authorization_key="k", reservation_id="r"))) == exists
    assert await rows(bank) == [("k:charge", pb.CHARGE, 150, "2030-01-01T12:00:00Z")]
    assert (await bank.ListEntries(pb.ListEntriesRequest(reservation_id="other"))).entries == []


async def test_a_caller_key_never_takes_a_derived_void_key(bank):
    """PR #14 round 4 finding 1: "k:void" is the Void row of "k", so a caller may not hold it, in either order."""
    exists = grpc.StatusCode.ALREADY_EXISTS
    await bank.Authorize(auth("a:void", cents=100))
    assert await refused(bank.Authorize(auth("a", cents=200))) == exists
    assert await refused(bank.Void(pb.VoidRequest(authorization_key="a", reservation_id="r"))) == exists
    await bank.Authorize(auth("b", cents=300))
    assert await refused(bank.Authorize(auth("b:void", cents=400))) == exists
    assert await refused(bank.Capture(pb.CaptureRequest(idempotency_key="b:void", reservation_id="r", amount_cents=400))) == exists
    await bank.Void(pb.VoidRequest(authorization_key="b", reservation_id="r"))
    await bank.Void(pb.VoidRequest(authorization_key="b", reservation_id="r"))  # a retry
    assert [(key, kind) for key, kind, *_ in await rows(bank)] == [("a:void", pb.AUTHORIZE), ("b", pb.AUTHORIZE), ("b:void", pb.VOID)]


async def test_a_capture_retry_matches_key_and_kind(bank):
    """PR #14 round 4 finding 2: a Capture with key "k:charge" is no retry of the CHARGE row of "k"."""
    exists = grpc.StatusCode.ALREADY_EXISTS
    await bank.Capture(pb.CaptureRequest(idempotency_key="k", reservation_id="r", amount_cents=150))
    assert await refused(bank.Capture(pb.CaptureRequest(idempotency_key="k:charge", reservation_id="r", amount_cents=150))) == exists
    again = await bank.Capture(pb.CaptureRequest(idempotency_key="k", reservation_id="r", amount_cents=150))
    assert (again.captured_cents, again.charged_cents) == (0, 150)
    await bank.Authorize(auth("a", cents=100))
    await bank.Capture(pb.CaptureRequest(idempotency_key="c", reservation_id="r", authorization_key="a", amount_cents=100))
    assert await refused(bank.Authorize(auth("c:charge"))) == exists
    again = await bank.Capture(pb.CaptureRequest(idempotency_key="c", reservation_id="r", authorization_key="a", amount_cents=100))
    assert (again.captured_cents, again.charged_cents) == (100, 0)
    assert [key for key, *_ in await rows(bank)] == ["k:charge", "a", "c"]


async def test_a_capture_never_reuses_a_key_a_void_closed(bank):
    """PR #14 round 5 finding 1: a Void before its Authorize closes the key, and a Capture without an authorization may not take it."""
    await bank.Void(pb.VoidRequest(authorization_key="k", reservation_id="r"))
    assert await refused(bank.Capture(pb.CaptureRequest(idempotency_key="k", reservation_id="r", amount_cents=150))) == grpc.StatusCode.ALREADY_EXISTS
    await bank.Void(pb.VoidRequest(authorization_key="k", reservation_id="r"))  # a retry still answers
    assert await rows(bank) == []


async def test_a_derived_key_is_never_a_key_a_caller_used(bank):
    """PR #14 round 6 finding 1: "k:charge" (and "k:void") may already be a caller's own key, used without a row under that name."""
    exists = grpc.StatusCode.ALREADY_EXISTS
    await bank.Capture(pb.CaptureRequest(idempotency_key="k:charge", reservation_id="r", amount_cents=100))  # writes k:charge:charge
    assert await refused(bank.Capture(pb.CaptureRequest(idempotency_key="k", reservation_id="r", amount_cents=100))) == exists
    again = await bank.Capture(pb.CaptureRequest(idempotency_key="k:charge", reservation_id="r", amount_cents=100))  # a retry
    assert (again.captured_cents, again.charged_cents) == (0, 100)
    await bank.Capture(pb.CaptureRequest(idempotency_key="v:void", reservation_id="r", amount_cents=100))  # writes v:void:charge
    assert await refused(bank.Void(pb.VoidRequest(authorization_key="v", reservation_id="r"))) == exists
    await bank.Void(pb.VoidRequest(authorization_key="w:void", reservation_id="r"))  # writes w:void:void
    assert await refused(bank.Void(pb.VoidRequest(authorization_key="w", reservation_id="r"))) == exists
    await bank.Void(pb.VoidRequest(authorization_key="w:void", reservation_id="r"))  # a retry still answers
    assert [key for key, *_ in await rows(bank)] == ["k:charge:charge", "v:void:charge"]


async def test_the_entries_of_a_reservation_come_in_pages(bank, monkeypatch):
    """Review of merged PR #14, finding 1 (card PR14-R8-1 = A): nothing is cut off after the first page."""
    monkeypatch.setattr(ledger, "PER_PAGE", 2)
    for n in range(5):
        await bank.Authorize(auth(f"k{n}"))
    await bank.Void(pb.VoidRequest(authorization_key="nothing", reservation_id="r"))  # amount 0: left out, and it fills no page
    found, page, pages = [], "", 0
    while True:
        r = await bank.ListEntries(pb.ListEntriesRequest(reservation_id="r", page_token=page))
        assert len(r.entries) <= 2
        found += [e.key for e in r.entries]
        page, pages = r.next_page_token, pages + 1
        if not page:
            break
    assert (found, pages) == ([f"k{n}" for n in range(5)], 3)
    assert await refused(bank.ListEntries(pb.ListEntriesRequest(reservation_id="r", page_token="x"))) == grpc.StatusCode.INVALID_ARGUMENT


async def test_open_authorizations_page_and_age(bank, monkeypatch):
    monkeypatch.setattr(ledger, "PER_PAGE", 2)
    for n in range(5):
        await bank.Authorize(auth(f"k{n}", rid=f"r{n}"))
    await bank.Void(pb.VoidRequest(authorization_key="k1", reservation_id="r1"))
    bank.now[0] += timedelta(minutes=10)
    await bank.Authorize(auth("young"))

    async def pages(before: str) -> list[list[tuple[str, str]]]:
        found, page = [], ""
        while True:
            r = await bank.ListOpenAuthorizations(pb.ListOpenAuthorizationsRequest(created_before=before, page_token=page))
            found.append([(a.authorization_key, a.reservation_id) for a in r.authorizations])
            page = r.next_page_token
            if not page:
                return found

    assert await pages("2030-01-01T12:10:00Z") == [[("k0", "r0"), ("k2", "r2")], [("k3", "r3"), ("k4", "r4")], []]
    assert await pages("2030-01-01T12:00:00Z") == [[]]
    for bad in ("x", "-1", "01"):
        assert await refused(bank.ListOpenAuthorizations(pb.ListOpenAuthorizationsRequest(
            created_before="2030-01-01T12:00:00Z", page_token=bad))) == grpc.StatusCode.INVALID_ARGUMENT


# --- P10-F4-T1: the host's share, written with the capture (cards D2, D3) --------------------------------------------------

def cap(key="c", auth_key="a", cents=12000, host="h1", base=8006, rid="r") -> pb.CaptureRequest:
    return pb.CaptureRequest(idempotency_key=key, reservation_id=rid, authorization_key=auth_key, amount_cents=cents, host_id=host,
                             share_base_cents=base)


async def test_a_capture_writes_the_host_s_share_in_the_same_call(bank):
    await bank.Authorize(auth("a", cents=10000))
    done = await bank.Capture(cap())
    assert (done.captured_cents, done.charged_cents, done.platform_fee_cents, done.host_earning_cents) == (10000, 2000, 1601, 6405)
    assert [(k, kind, c) for k, kind, c, _ in await rows(bank)] == [
        ("a", pb.AUTHORIZE, 10000), ("c", pb.CAPTURE, 10000), ("c:charge", pb.CHARGE, 2000), ("c:fee", pb.PLATFORM_FEE, 1601),
        ("c:host", pb.HOST_EARNING, 6405)]
    again = await bank.Capture(cap())
    assert (again.platform_fee_cents, again.host_earning_cents) == (1601, 6405), "a replay writes nothing and answers the same"
    assert len(await rows(bank)) == 5
    for other in (cap(host="h2"), cap(base=8000), cap(host="", base=0)):
        assert await refused(bank.Capture(other)) == grpc.StatusCode.ALREADY_EXISTS


async def test_no_share_for_a_company_vehicle_and_the_share_s_bounds(bank):
    await bank.Authorize(auth("a", cents=100))
    for bad in (cap(cents=100, base=101), cap(cents=100, base=-1), cap(cents=100, host="", base=1)):
        assert await refused(bank.Capture(bad)) == grpc.StatusCode.INVALID_ARGUMENT
    done = await bank.Capture(cap(cents=100, host="h1", base=0))
    assert (done.platform_fee_cents, done.host_earning_cents) == (0, 0)
    assert [kind for _, kind, _, _ in await rows(bank)] == [pb.AUTHORIZE, pb.CAPTURE]
    assert (await bank.ListHostEarnings(pb.ListHostEarningsRequest(host_id="h1"))).entries == []


def test_the_fee_rounds_half_up_and_the_earning_is_the_rest():
    assert [ledger.platform_fee(b, 20) for b in (8006, 2, 3, 0, 7)] == [1601, 0, 1, 0, 1]
    assert [ledger.platform_fee(5, p) for p in (0, 10, 30, 100)] == [0, 1, 2, 5]


async def test_earning_plus_fee_is_the_base_for_1000_random_amounts(bank):
    """P10 exit (Plan section 7): through the ledger, and read back in pages. The seed is fixed, so a red run can be repeated."""
    import random
    bases = [random.Random(10 + n).randint(1, 2_000_000) for n in range(1000)]
    for n, base in enumerate(bases):
        done = await bank.Capture(pb.CaptureRequest(idempotency_key=f"c{n}", reservation_id=f"r{n}", amount_cents=base + 825, host_id="h1", share_base_cents=base))
        assert done.platform_fee_cents + done.host_earning_cents == base
        assert done.platform_fee_cents == (base * 20 + 50) // 100 and done.host_earning_cents >= 0
    read, page = {}, ""
    while True:
        r = await bank.ListHostEarnings(pb.ListHostEarningsRequest(host_id="h1", page_token=page))
        read.update({e.reservation_id: e.platform_fee_cents + e.host_earning_cents for e in r.entries})
        page = r.next_page_token
        if not page:
            break
    assert read == {f"r{n}": base for n, base in enumerate(bases)}


async def test_a_derived_share_key_is_never_a_caller_s_key(bank):
    await bank.Authorize(auth("a", cents=100))
    await bank.Capture(cap(cents=100, base=50))
    assert await refused(bank.Authorize(auth("c:host"))) == grpc.StatusCode.ALREADY_EXISTS
    assert await refused(bank.Authorize(auth("c:fee"))) == grpc.StatusCode.ALREADY_EXISTS
    await bank.Authorize(auth("x:fee", rid="s"))
    await bank.Authorize(auth("b", rid="s"))
    assert await refused(bank.Capture(cap(key="x", auth_key="b", cents=100, base=50, rid="s"))) == grpc.StatusCode.ALREADY_EXISTS


async def test_host_earnings_newest_first_in_pages(bank, monkeypatch):
    monkeypatch.setattr(ledger, "PER_PAGE", 2)
    for n in range(3):
        await bank.Authorize(auth(f"a{n}", cents=100, rid=f"r{n}"))
        bank.now[0] += timedelta(hours=1)
        await bank.Capture(cap(key=f"c{n}", auth_key=f"a{n}", cents=100, base=10 * (n + 1), rid=f"r{n}"))
    await bank.Authorize(auth("z", cents=100, rid="other"))
    await bank.Capture(cap(key="cz", auth_key="z", cents=100, host="h9", base=100, rid="other"))
    first = await bank.ListHostEarnings(pb.ListHostEarningsRequest(host_id="h1"))
    assert [(e.reservation_id, e.platform_fee_cents, e.host_earning_cents) for e in first.entries] == [("r2", 6, 24), ("r1", 4, 16)]
    assert first.entries[0].created_at == "2030-01-01T15:00:00Z" and first.next_page_token
    last = await bank.ListHostEarnings(pb.ListHostEarningsRequest(host_id="h1", page_token=first.next_page_token))
    assert [(e.reservation_id, e.platform_fee_cents, e.host_earning_cents) for e in last.entries] == [("r0", 2, 8)] and not last.next_page_token
    for bad in (pb.ListHostEarningsRequest(), pb.ListHostEarningsRequest(host_id="h1", page_token="x")):
        assert await refused(bank.ListHostEarnings(bad)) == grpc.StatusCode.INVALID_ARGUMENT


def test_the_fee_percent_setting():
    from payment_service.grpc_server import fee_percent_from
    assert [fee_percent_from(t) for t in (None, "", " 15 ", "0", "100")] == [20, 20, 15, 0, 100]
    for bad in ("-1", "101", "12.5", "x"):
        with pytest.raises(RuntimeError):
            fee_percent_from(bad)
