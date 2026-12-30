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
