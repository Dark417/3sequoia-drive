import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import grpc
from fastapi import FastAPI, Request

from strawberry.fastapi import GraphQLRouter

from fleet_service.db import init_db, make_engine, make_session_factory
from fleet_service.grpc_server import start_grpc_server
from fleet_service.schema import schema
from fleet_service.user_client import UserClient
from sequoia_common.auth import bearer, load_secret, verify_identity


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.secret = load_secret()  # refuses to start without a usable JWT_SECRET
    app.state.clock = utc_now
    engine = make_engine()
    await init_db(engine)
    app.state.session_factory = make_session_factory(engine)
    grpc_server, _ = await start_grpc_server(app.state.session_factory, int(os.environ.get("FLEET_GRPC_PORT", "50063")))
    user_channel = grpc.aio.insecure_channel(os.environ.get("USER_GRPC_TARGET", "localhost:50062"))  # P9: listMyVehicle
    app.state.users = UserClient(user_channel)
    yield
    await user_channel.close()
    await grpc_server.stop(grace=1)
    await engine.dispose()


app = FastAPI(title="fleet-service", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def get_context(request: Request) -> dict:
    s = request.app.state
    # None for a missing, malformed, expired or forged token, as in booking-service; Admin and host operations (P9) look at it.
    who = verify_identity(bearer(request.headers.get("authorization")), s.secret, s.clock())
    return {"session_factory": s.session_factory, "clock": s.clock, "identity": who, "users": s.users}


app.include_router(GraphQLRouter(schema, context_getter=get_context, graphql_ide=None), prefix="/graphql")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
