import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from sequoia_common.compat import remember_missing_sniffio

remember_missing_sniffio()  # before httpx is imported

import httpx  # noqa: E402
from fastapi import FastAPI, Request
from strawberry.fastapi import GraphQLRouter

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sequoia_common.auth import load_secret, normalize_email
from sequoia_common.ratelimit import (DEFAULT_POLICY_FILE, InProcessCounterStore, LocalCacheCounterStore,
                                      RateLimitCounterStore, load_policy_file)
from user_service.db import init_db, make_engine, make_session_factory
from user_service.grpc_server import start_grpc_server
from user_service.models import User
from user_service.schema import schema

log = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def build_login_store(client: httpx.AsyncClient) -> RateLimitCounterStore:
    """The local-cache service when LOCAL_CACHE_URL is set (fails open), else counters in this process."""
    url = os.environ.get("LOCAL_CACHE_URL", "").strip()
    if url:
        return LocalCacheCounterStore(url, client)
    return InProcessCounterStore(lambda: time.monotonic_ns() // 1_000_000)


async def seed_staff(session_factory: async_sessionmaker[AsyncSession]) -> None:
    """SEED_STAFF_EMAIL (card D7): make that registered account STAFF. APP_ENV=local only; never creates an account."""
    raw = os.environ.get("SEED_STAFF_EMAIL", "").strip()
    if not raw:
        return
    if os.environ.get("APP_ENV") != "local":
        log.warning("SEED_STAFF_EMAIL is ignored: it works with APP_ENV=local only")
        return
    email = normalize_email(raw)
    async with session_factory() as session:
        changed = await session.execute(update(User).where(User.email == email, User.role == "CUSTOMER").values(role="STAFF"))
        await session.commit()
        if changed.rowcount == 1:
            log.info("SEED_STAFF_EMAIL: the account is STAFF now")
        elif await session.scalar(select(User.id).where(User.email == email)) is None:
            log.info("SEED_STAFF_EMAIL: no such account yet; register it, then restart user-service")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.secret = load_secret()  # refuses to start without a usable JWT_SECRET
    engine = make_engine()
    await init_db(engine)
    app.state.session_factory = make_session_factory(engine)
    await seed_staff(app.state.session_factory)
    app.state.clock = utc_now
    # the same policy file as api-gateway; "login" is read once at start-up (a missing one refuses to start)
    policy_file = os.environ.get("GATEWAY_RL_POLICY_FILE", "").strip() or DEFAULT_POLICY_FILE
    app.state.login_rules = load_policy_file(policy_file)["login"].rules()
    cache_client = httpx.AsyncClient(timeout=1.0)
    app.state.login_store = build_login_store(cache_client)
    grpc_server, _ = await start_grpc_server(app.state.session_factory, int(os.environ.get("USER_GRPC_PORT", "50062")))
    yield
    await grpc_server.stop(grace=1)
    await cache_client.aclose()
    await engine.dispose()


# GraphQL only: no docs or OpenAPI routes, so every path but /graphql and /healthz is a 404.
app = FastAPI(title="user-service", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def get_context(request: Request) -> dict:
    s = request.app.state
    return {
        "session_factory": s.session_factory, "secret": s.secret, "clock": s.clock,
        "authorization": request.headers.get("authorization"),
        "login_store": s.login_store, "login_rules": s.login_rules,
    }


app.include_router(GraphQLRouter(schema, context_getter=get_context, graphql_ide=None), prefix="/graphql")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
