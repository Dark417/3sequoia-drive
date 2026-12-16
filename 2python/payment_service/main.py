import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from payment_service.db import init_db, make_engine, make_session_factory
from payment_service.grpc_server import start_grpc_server


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = make_engine()
    await init_db(engine)
    grpc_server, _ = await start_grpc_server(make_session_factory(engine), int(os.environ.get("PAYMENT_GRPC_PORT", "50065")))
    yield
    await grpc_server.stop(grace=1)
    await engine.dispose()


# No GraphQL here: only booking-service talks to payment-service, over gRPC. Every path but /healthz is a 404.
app = FastAPI(title="payment-service", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
