"""East-west gRPC API of user-service (contracts/proto/user/v1/user.proto). Status codes follow the proto header."""
import grpc
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sequoia_common.auth import normalize_email
from sequoia_common.grpc_loopback import start_on_loopback
from sequoia_common.ids import parse_id
from sequoia_proto.user.v1 import user_pb2, user_pb2_grpc
from user_service.models import User


class UserServicer(user_pb2_grpc.UserServiceServicer):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    async def GetCustomer(self, request, context):
        return await self._customer(User.id == parse_id(request.id), context)  # a malformed id is None: no row

    async def FindCustomerByEmail(self, request, context):
        return await self._customer(User.email == normalize_email(request.email), context)  # the same for an email

    async def _customer(self, condition, context) -> user_pb2.Customer:
        async with self._sf() as session:
            row = await session.scalar(select(User).where(condition))
        if row is None:
            await context.abort(grpc.StatusCode.NOT_FOUND, "no such account")
        return user_pb2.Customer(
            id=str(row.id), email=row.email,
            license_expires_on=row.license_expires_on.isoformat() if row.license_expires_on else "",
            phone=(row.phone or "") if row.full_name is not None else "",  # P9: empty while no profile is saved
        )


async def start_grpc_server(session_factory: async_sessionmaker[AsyncSession], port: int = 0) -> tuple[grpc.aio.Server, int]:
    """Start serving (port 0 = pick a free one). Returns the server and the port."""
    server = grpc.aio.server()
    user_pb2_grpc.add_UserServiceServicer_to_server(UserServicer(session_factory), server)
    return server, await start_on_loopback(server, port)
