"""Steps 2, 3 and 5 of a request: body size, edge identity, forwarding (Design Doc 4.9, Tasks 5.2)."""

import uuid
from datetime import datetime, timezone

import httpx
from fastapi import Request, Response
from fastapi.responses import JSONResponse

from api_gateway.balancing import UpstreamBalancer
from sequoia_common.auth import bearer, verify_token

MAX_BODY_BYTES = 100 * 1024
UPSTREAM_TIMEOUT = httpx.Timeout(10.0, connect=2.0)
_PASSED_ON = ("content-type", "accept")  # plus a valid authorization; nothing else reaches the upstream


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"errors": [{"message": message, "extensions": {"code": code}}]}, status_code=status)


async def read_body(request: Request) -> bytes | None:
    """The body, or None as soon as it passes MAX_BODY_BYTES (the rest is never read)."""
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def token_subject(request: Request, secret: str) -> str | None:
    """The `sub` of a valid bearer token, else None (no header, or a bad one)."""
    auth = request.headers.get("authorization")
    return verify_token(bearer(auth), secret, datetime.now(timezone.utc)) if auth else None


def upstream_headers(request: Request, sub: str | None) -> dict[str, str]:
    """A valid token (`sub` set) goes on as it is; an invalid one is dropped, so downstream sees nobody signed in."""
    # httpx refuses a non-ASCII header value (UnicodeEncodeError): such a value is dropped, the request id replaced.
    headers = {k: request.headers[k] for k in _PASSED_ON if k in request.headers and request.headers[k].isascii()}
    if sub:
        headers["authorization"] = request.headers["authorization"]
    request_id = request.headers.get("x-request-id")
    headers["x-request-id"] = request_id if request_id and request_id.isascii() else uuid.uuid4().hex
    return headers


async def forward(client: httpx.AsyncClient, balancer: UpstreamBalancer, method: str, target: str,
                  headers: dict[str, str], body: bytes) -> Response:
    """Send to one upstream; only when the connection could not be made, try one other replica."""
    failed = None
    for _ in range(2):
        upstream = balancer.pick(exclude=failed)
        if upstream is None:
            break
        try:
            r = await client.request(method, upstream + target, headers=headers, content=body)
        except (httpx.ConnectError, httpx.ConnectTimeout):  # nothing was sent: safe to retry
            balancer.mark_down(upstream)
            failed = upstream
            continue
        except httpx.TimeoutException:
            return error(504, "UPSTREAM_TIMEOUT", "The upstream did not answer within 10 seconds.")
        except httpx.HTTPError:  # sent, then the upstream dropped: a mutation may have run, so no retry
            return error(502, "UPSTREAM_ERROR", "The upstream closed the connection before answering.")
        out = {"x-upstream": upstream}
        if "content-type" in r.headers:
            out["content-type"] = r.headers["content-type"]
        return Response(r.content, status_code=r.status_code, headers=out)
    return error(503, "UPSTREAM_UNAVAILABLE", "No healthy upstream is available.")
