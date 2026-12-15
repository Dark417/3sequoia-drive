"""booking's view of user-service's gRPC API (P5): who a customer is and when the licence expires."""
from dataclasses import dataclass
from datetime import date

import grpc

from sequoia_common.auth import normalize_email
from sequoia_proto.user.v1 import user_pb2, user_pb2_grpc

TIMEOUT_SECONDS = 10


class UserServiceError(Exception):
    """user-service is unreachable or answered unexpectedly. Never "no such customer"."""


class UserServiceUnreachableError(UserServiceError):
    """Only gRPC UNAVAILABLE and DEADLINE_EXCEEDED: the call did not get an answer."""


@dataclass(frozen=True)
class Customer:
    id: str
    license_expires_on: date | None


class UserClient:
    def __init__(self, channel: grpc.aio.Channel):
        self._stub = user_pb2_grpc.UserServiceStub(channel)

    async def get_customer(self, customer_id: str, timeout: float = TIMEOUT_SECONDS) -> Customer | None:
        return await self._ask("GetCustomer", user_pb2.GetCustomerRequest(id=customer_id), timeout)

    async def find_by_email(self, email: str) -> Customer | None:
        normal = normalize_email(email)  # first: protobuf cannot encode a lone surrogate
        return await self._ask("FindCustomerByEmail", user_pb2.FindCustomerByEmailRequest(email=normal)) if normal else None

    async def _ask(self, call: str, request, timeout: float = TIMEOUT_SECONDS) -> Customer | None:
        """None when there is no such account."""
        try:
            reply = await getattr(self._stub, call)(request, timeout=timeout)
        except grpc.aio.AioRpcError as e:
            if e.code() == grpc.StatusCode.NOT_FOUND:
                return None
            kind = (UserServiceUnreachableError if e.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED)
                    else UserServiceError)
            raise kind(f"{call} failed: {e.code().name}") from e
        expires = reply.license_expires_on
        return Customer(reply.id, date.fromisoformat(expires) if expires else None)
