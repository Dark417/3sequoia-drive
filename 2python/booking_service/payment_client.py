"""booking's view of payment-service's gRPC API (P7, contracts/proto/payment/v1/payment.proto)."""
import time
from datetime import datetime
from typing import NamedTuple

import grpc

from sequoia_common.scalars import format_datetime, parse_datetime
from sequoia_proto.payment.v1 import payment_pb2, payment_pb2_grpc

TIMEOUT_SECONDS = 3


class PaymentError(Exception):
    """payment-service is unreachable or answered unexpectedly. Never "declined"."""


class PaymentUnreachableError(PaymentError):
    """Only gRPC UNAVAILABLE and DEADLINE_EXCEEDED: the call did not get an answer, and may have been written all the same."""


class DeclinedError(Exception):
    pass


class Entry(NamedTuple):
    kind: str  # EntryKind of the proto
    amount_cents: int
    at: datetime


class HostShare(NamedTuple):
    reservation_id: str
    platform_fee_cents: int
    host_earning_cents: int


class PaymentClient:
    def __init__(self, channel: grpc.aio.Channel):
        self._stub = payment_pb2_grpc.PaymentServiceStub(channel)

    async def authorize(self, key: str, reservation_id: str, amount_cents: int, card: str, timeout: float = TIMEOUT_SECONDS) -> None:
        """`card`: a PaymentMethod enum name. DeclinedError when the bank says no."""
        reply = await self._ask("Authorize", payment_pb2.AuthorizeRequest(
            idempotency_key=key, reservation_id=reservation_id, amount_cents=amount_cents, card=payment_pb2.TestCard.Value(card)), timeout)
        if not reply.approved:
            raise DeclinedError(reservation_id)

    async def capture(self, key: str, reservation_id: str, authorization_key: str, amount_cents: int, timeout: float = TIMEOUT_SECONDS,
                      host_id: str = "", share_base_cents: int = 0) -> None:
        """`authorization_key` "": the reservation has none, all of it is charged. P10: `host_id` and `share_base_cents` (card D3) make
        payment-service write the host's share with the capture; "" and 0 for a company vehicle."""
        await self._ask("Capture", payment_pb2.CaptureRequest(
            idempotency_key=key, reservation_id=reservation_id, authorization_key=authorization_key, amount_cents=amount_cents,
            host_id=host_id, share_base_cents=share_base_cents), timeout)

    async def host_earnings(self, host_id: str, page: str, timeout: float = TIMEOUT_SECONDS) -> tuple[list[HostShare], str]:
        """P10: one page of the host's shares, newest first, and what to pass as `page` for the next ("" after the last)."""
        reply = await self._ask("ListHostEarnings", payment_pb2.ListHostEarningsRequest(host_id=host_id, page_token=page), timeout)
        return [HostShare(e.reservation_id, e.platform_fee_cents, e.host_earning_cents) for e in reply.entries], reply.next_page_token

    async def void(self, authorization_key: str, reservation_id: str, timeout: float = TIMEOUT_SECONDS) -> None:
        await self._ask("Void", payment_pb2.VoidRequest(authorization_key=authorization_key, reservation_id=reservation_id), timeout)

    async def entries(self, reservation_id: str, timeout: float = TIMEOUT_SECONDS) -> list[Entry]:
        """Every page (card PR14-R8-1); `timeout` is for all of them together."""
        stop_at, found, page = time.monotonic() + timeout, [], ""
        while True:
            reply = await self._ask("ListEntries", payment_pb2.ListEntriesRequest(reservation_id=reservation_id, page_token=page), stop_at - time.monotonic())
            found += [Entry(payment_pb2.EntryKind.Name(e.kind), e.amount_cents, parse_datetime(e.created_at)) for e in reply.entries]
            page = reply.next_page_token
            if not page:
                return found

    async def open_authorizations(self, created_before: datetime, page: str, timeout: float = TIMEOUT_SECONDS) -> tuple[list[tuple[str, str]], str]:
        """One page of (authorization key, reservation id), and what to pass as `page` for the next ("" after the last)."""
        reply = await self._ask("ListOpenAuthorizations", payment_pb2.ListOpenAuthorizationsRequest(
            created_before=format_datetime(created_before), page_token=page), timeout)
        return [(a.authorization_key, a.reservation_id) for a in reply.authorizations], reply.next_page_token

    async def _ask(self, call: str, request, timeout: float):
        try:
            return await getattr(self._stub, call)(request, timeout=timeout)
        except grpc.aio.AioRpcError as e:
            kind = PaymentUnreachableError if e.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED) else PaymentError
            raise kind(f"{call} failed: {e.code().name}") from e
