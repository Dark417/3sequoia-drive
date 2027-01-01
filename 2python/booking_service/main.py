import asyncio
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import grpc
from fastapi import FastAPI, Request
from strawberry.fastapi import GraphQLRouter

from booking_service import pending
from booking_service.db import init_db, make_engine, make_session_factory
from booking_service.fleet_client import FleetClient
from booking_service.no_show import load_grace, run_every_minute
from booking_service.orphans import run_every_hour
from booking_service.payment_client import PaymentClient
from booking_service.schema import schema
from booking_service.user_client import UserClient
from sequoia_common.auth import bearer, load_secret, verify_identity


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.secret = load_secret()  # refuses to start without a usable JWT_SECRET
    app.state.no_show_grace = load_grace()
    engine = make_engine()
    await init_db(engine)
    app.state.session_factory = make_session_factory(engine)
    channel = grpc.aio.insecure_channel(os.environ.get("FLEET_GRPC_TARGET", "localhost:50063"))
    app.state.fleet = FleetClient(channel)
    user_channel = grpc.aio.insecure_channel(os.environ.get("USER_GRPC_TARGET", "localhost:50062"))
    app.state.users = UserClient(user_channel)
    payment_channel = grpc.aio.insecure_channel(os.environ.get("PAYMENT_GRPC_TARGET", "localhost:50065"))
    app.state.payments = PaymentClient(payment_channel)
    app.state.clock = utc_now
    stop = asyncio.Event()
    jobs = asyncio.gather(
        run_every_minute(app.state.session_factory, app.state.fleet, app.state.payments, app.state.clock, app.state.no_show_grace, stop),
        run_every_hour(app.state.session_factory, app.state.fleet, app.state.payments, app.state.clock, stop),
        pending.run_every_minute(app.state.session_factory, app.state.fleet, app.state.payments, stop))
    yield
    stop.set()
    # Never cancelled: a connection that is cancelled while it closes can make aiosqlite 0.22 wait for ever, and the process stays.
    # The jobs end by themselves, within about 8 s (no_show.MARK_SECONDS), before dev.py kills the service (10 s).
    await jobs
    await payment_channel.close()
    await user_channel.close()
    await channel.close()
    await engine.dispose()


# GraphQL only: no docs or OpenAPI routes, so every path but /graphql and /healthz is a 404.
app = FastAPI(title="booking-service", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def get_context(request: Request) -> dict:
    s = request.app.state
    # None for a missing, malformed, expired or forged token (Design Doc 4.8). customer_id is the token's sub.
    who = verify_identity(bearer(request.headers.get("authorization")), s.secret, s.clock())
    return {"session_factory": s.session_factory, "fleet": s.fleet, "users": s.users, "payments": s.payments, "clock": s.clock, "no_show_grace": s.no_show_grace,
            "customer_id": who.sub if who else None, "is_staff": who is not None and who.is_staff,
            "is_admin": who is not None and who.is_admin}


app.include_router(GraphQLRouter(schema, context_getter=get_context, graphql_ide=None), prefix="/graphql")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
