from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from strawberry.fastapi import GraphQLRouter

from sequoia_common.auth import load_secret
from user_service.db import init_db, make_engine, make_session_factory
from user_service.schema import schema


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.secret = load_secret()  # refuses to start without a usable JWT_SECRET
    engine = make_engine()
    await init_db(engine)
    app.state.session_factory = make_session_factory(engine)
    app.state.clock = utc_now
    yield
    await engine.dispose()


# GraphQL only: no docs or OpenAPI routes, so every path but /graphql and /healthz is a 404.
app = FastAPI(title="user-service", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def get_context(request: Request) -> dict:
    s = request.app.state
    return {
        "session_factory": s.session_factory, "secret": s.secret, "clock": s.clock,
        "authorization": request.headers.get("authorization"),
    }


app.include_router(GraphQLRouter(schema, context_getter=get_context, graphql_ide=None), prefix="/graphql")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
