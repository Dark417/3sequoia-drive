"""Step 4 of a request: whose request is this, and may it pass (Design Doc 4.9, Tasks 5.2)."""

import math

from fastapi import Request, Response

from api_gateway.policy import PolicyProvider
from api_gateway.proxy import error
from sequoia_common.ratelimit import RateLimitCounterStore


def client_key(sub: str | None, request: Request) -> tuple[str, str]:
    """(counter key, policy name). A valid token's subject, else the peer address; X-Forwarded-For can be forged."""
    if sub:
        return f"user:{sub}", "user"
    peer = request.client.host if request.client else "unknown"
    return f"ip:{peer}", "anonymous"


def too_many(retry_after_ms: int) -> Response:
    r = error(429, "RATE_LIMITED", "Too many requests. Please wait a moment and try again.")
    r.headers["retry-after"] = str(max(1, math.ceil(retry_after_ms / 1000)))
    return r


async def refuse_if_limited(store: RateLimitCounterStore, policies: PolicyProvider, sub: str | None,
                            request: Request) -> Response | None:
    """None when the request may go on (it is then counted); otherwise the 429 to answer with."""
    key, policy = client_key(sub, request)
    decision = await store.record_and_allow(key, policies.get(policy).rules())
    return None if decision.allowed else too_many(decision.retry_after_ms)
