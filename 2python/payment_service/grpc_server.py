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
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], clock: Callable[[], datetime], timeout_card_seconds: float):
        self._sf, self._clock, self._timeout_card_seconds = session_factory, clock, timeout_card_seconds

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
            if len(request.authorization_key) > KEY_LENGTH:
                raise ValueError("authorization_key is too long")
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        captured, charged = await _answer(context, ledger.capture(
            self._sf, request.idempotency_key, request.reservation_id, request.authorization_key or None, request.amount_cents, self._now()))
        return payment_pb2.CaptureResponse(captured_cents=captured, charged_cents=charged)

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
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        rows = await ledger.entries(self._sf, request.reservation_id)
        return payment_pb2.ListEntriesResponse(entries=[payment_pb2.LedgerEntry(
            key=r.key, kind=payment_pb2.EntryKind.Value(r.kind), amount_cents=r.amount_cents, created_at=format_datetime(r.created_at)) for r in rows])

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
                            timeout_card_seconds: float = TIMEOUT_CARD_SECONDS) -> tuple[grpc.aio.Server, int]:
    """Start serving (port 0 = pick a free one). Returns the server and the port."""
    server = grpc.aio.server()
    payment_pb2_grpc.add_PaymentServiceServicer_to_server(PaymentServicer(session_factory, clock, timeout_card_seconds), server)
    return server, await start_on_loopback(server, port)
