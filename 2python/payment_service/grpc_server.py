"""East-west gRPC API of payment-service (contracts/proto/payment/v1/payment.proto). Status codes follow the proto header."""
import asyncio
from collections.abc import Callable
from datetime import datetime, timezone

import grpc
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from payment_service import ledger
from sequoia_common.grpc_loopback import start_on_loopback
from sequoia_common.ids import parse_id
from sequoia_common.scalars import format_datetime, parse_datetime
from sequoia_proto.payment.v1 import payment_pb2, payment_pb2_grpc

KEY_LENGTH = 200
TIMEOUT_CARD_SECONDS = 10
DEFAULT_FEE_PERCENT = 20  # card D2; PLATFORM_FEE_PERCENT overrides it (main.py)
CARDS = (payment_pb2.TEST_APPROVED, payment_pb2.TEST_DECLINED, payment_pb2.TEST_TIMEOUT)


def _keys(**values: str) -> None:
    for name, value in values.items():
        if not value or len(value) > KEY_LENGTH:
            raise ValueError(f"{name} must have 1 to {KEY_LENGTH} characters")


def _amount(cents: int) -> None:
    if cents < 1:
        raise ValueError("amount_cents must be 1 or more")


async def _answer(context, call):
    """The result of a ledger call, its errors as gRPC status codes."""
    try:
        return await call
    except ledger.KeyReusedError as e:
        await context.abort(grpc.StatusCode.ALREADY_EXISTS, f"used before for something else: {e}")
    except ledger.NotPossibleError as e:
        await context.abort(grpc.StatusCode.FAILED_PRECONDITION, str(e))
    except ledger.UnknownAuthorizationError as e:
        await context.abort(grpc.StatusCode.NOT_FOUND, f"no such authorization of this reservation: {e}")


class PaymentServicer(payment_pb2_grpc.PaymentServiceServicer):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], clock: Callable[[], datetime], timeout_card_seconds: float,
                 fee_percent: int = DEFAULT_FEE_PERCENT):
        self._sf, self._clock, self._timeout_card_seconds, self._fee_percent = session_factory, clock, timeout_card_seconds, fee_percent

    def _now(self) -> datetime:
        return self._clock().replace(microsecond=0)

    async def Authorize(self, request, context):
        try:
            _keys(idempotency_key=request.idempotency_key, reservation_id=request.reservation_id)
            _amount(request.amount_cents)
            if request.card not in CARDS:
                raise ValueError("unknown card")
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        if request.card == payment_pb2.TEST_TIMEOUT:
            await asyncio.sleep(self._timeout_card_seconds)  # before the ledger: a Void may come first
        approved = await _answer(context, ledger.authorize(
            self._sf, request.idempotency_key, request.reservation_id, request.amount_cents, request.card == payment_pb2.TEST_DECLINED, self._now()))
        return payment_pb2.AuthorizeResponse(approved=approved)

    async def Capture(self, request, context):
        try:
            _keys(idempotency_key=request.idempotency_key, reservation_id=request.reservation_id)
            _amount(request.amount_cents)
            if len(request.authorization_key) > KEY_LENGTH or len(request.host_id) > KEY_LENGTH:
                raise ValueError("authorization_key or host_id is too long")
            if not 0 <= request.share_base_cents <= request.amount_cents or request.share_base_cents > 0 and not request.host_id:
                raise ValueError("share_base_cents is 0 to amount_cents, and above 0 only with host_id")
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        done = await _answer(context, ledger.capture(
            self._sf, request.idempotency_key, request.reservation_id, request.authorization_key or None, request.amount_cents, self._now(),
            request.host_id or None, request.share_base_cents, self._fee_percent))
        return payment_pb2.CaptureResponse(captured_cents=done.captured_cents, charged_cents=done.charged_cents,
                                           platform_fee_cents=done.platform_fee_cents, host_earning_cents=done.host_earning_cents)

    async def Void(self, request, context):
        try:
            _keys(authorization_key=request.authorization_key, reservation_id=request.reservation_id)
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        await _answer(context, ledger.void(self._sf, request.authorization_key, request.reservation_id, self._now()))
        return payment_pb2.VoidResponse()

    async def ListEntries(self, request, context):
        try:
            _keys(reservation_id=request.reservation_id)
            after = parse_id(request.page_token or "0")
            if after is None:
                raise ValueError(f"malformed page_token {request.page_token!r}")
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        rows, following = await ledger.entries(self._sf, request.reservation_id, after)
        return payment_pb2.ListEntriesResponse(entries=[payment_pb2.LedgerEntry(
            key=r.key, kind=payment_pb2.EntryKind.Value(r.kind), amount_cents=r.amount_cents, created_at=format_datetime(r.created_at)) for r in rows],
            next_page_token="" if following is None else str(following))

    async def ListHostEarnings(self, request, context):
        try:
            _keys(host_id=request.host_id)
            before = parse_id(request.page_token) if request.page_token else None
            if request.page_token and before is None:
                raise ValueError(f"malformed page_token {request.page_token!r}")
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        rows, following = await ledger.host_earnings(self._sf, request.host_id, before)
        return payment_pb2.ListHostEarningsResponse(entries=[payment_pb2.HostEarningEntry(
            reservation_id=r.reservation_id, platform_fee_cents=r.platform_fee_cents, host_earning_cents=r.host_earning_cents,
            created_at=format_datetime(r.created_at)) for r in rows], next_page_token="" if following is None else str(following))

    async def ListOpenAuthorizations(self, request, context):
        try:
            created_before = parse_datetime(request.created_before)
            after = parse_id(request.page_token or "0")
            if after is None:
                raise ValueError(f"malformed page_token {request.page_token!r}")
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        rows, following = await ledger.open_authorizations(self._sf, created_before, after)
        return payment_pb2.ListOpenAuthorizationsResponse(
            authorizations=[payment_pb2.OpenAuthorization(authorization_key=r.key, reservation_id=r.reservation_id) for r in rows],
            next_page_token="" if following is None else str(following))


async def start_grpc_server(session_factory: async_sessionmaker[AsyncSession], port: int = 0, *,
                            clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                            timeout_card_seconds: float = TIMEOUT_CARD_SECONDS,
                            fee_percent: int = DEFAULT_FEE_PERCENT) -> tuple[grpc.aio.Server, int]:
    """Start serving (port 0 = pick a free one). Returns the server and the port."""
    server = grpc.aio.server()
    payment_pb2_grpc.add_PaymentServiceServicer_to_server(PaymentServicer(session_factory, clock, timeout_card_seconds, fee_percent), server)
    return server, await start_on_loopback(server, port)


def fee_percent_from(text: str | None) -> int:
    """PLATFORM_FEE_PERCENT: a whole number 0 to 100, default 20 (card D2); anything else refuses to start."""
    text = (text or "").strip() or str(DEFAULT_FEE_PERCENT)
    if not text.isdigit() or not 0 <= int(text) <= 100:
        raise RuntimeError(f"PLATFORM_FEE_PERCENT must be a whole number from 0 to 100, not {text!r}")
    return int(text)
