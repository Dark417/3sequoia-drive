"""fleet's view of user-service's gRPC API (P9): whether a host has a profile yet (contracts/proto/user/v1/user.proto)."""
import grpc

from sequoia_proto.user.v1 import user_pb2, user_pb2_grpc

TIMEOUT_SECONDS = 10


class UserClient:
    def __init__(self, channel: grpc.aio.Channel):
        self._stub = user_pb2_grpc.UserServiceStub(channel)

    async def phone(self, user_id: str) -> str | None:
        """The profile's phone number; "" without a profile, None when there is no such account. Other failures raise."""
        try:
            reply = await self._stub.GetCustomer(user_pb2.GetCustomerRequest(id=user_id), timeout=TIMEOUT_SECONDS)
        except grpc.aio.AioRpcError as e:
            if e.code() == grpc.StatusCode.NOT_FOUND:
                return None
            raise
        return reply.phone
