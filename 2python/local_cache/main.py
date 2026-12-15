"""local-cache: the rate limit counters for the local environment, over HTTP + JSON (Design Doc 4.9)."""

import time
from collections.abc import Callable

from fastapi import FastAPI, Request
from pydantic import BaseModel, Field, StrictInt

from sequoia_common.ratelimit import InProcessCounterStore, Rule


class RuleIn(BaseModel):
    limit: StrictInt = Field(gt=0)
    window_ms: StrictInt = Field(gt=0)


class RecordIn(BaseModel):
    key: str = Field(min_length=1, max_length=256)
    rules: list[RuleIn] = Field(min_length=1, max_length=8)


def monotonic_ms() -> int:
    return time.monotonic_ns() // 1_000_000


def create_app(clock: Callable[[], int] = monotonic_ms) -> FastAPI:
    """`clock` returns this process's current time in ms; tests inject a fake one."""
    # No docs or OpenAPI routes: only /healthz and /v1/record exist.
    app = FastAPI(title="local-cache", docs_url=None, redoc_url=None, openapi_url=None)
    store = InProcessCounterStore(clock)

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.post("/v1/record")
    async def record(body: RecordIn, request: Request) -> dict:
        d = await store.record_and_allow(body.key, [Rule(r.limit, r.window_ms) for r in body.rules])
        return {"allowed": d.allowed, "retry_after_ms": d.retry_after_ms}

    return app


app = create_app()
