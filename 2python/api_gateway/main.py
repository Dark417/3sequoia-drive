"""api-gateway: route, size, identity, then forward to a graphql-gateway replica (Design Doc 4.9).

The handler knows only the RouteMatcher and UpstreamBalancer interfaces; the implementations are bound
once at start-up from the environment. Rate limiting (step 4) comes in P3-4.
"""

from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from api_gateway.balancing import AwsAlbPassthroughBalancer, NaiveRoundRobinBalancer, UpstreamBalancer
from api_gateway.config import load_settings
from api_gateway.proxy import UPSTREAM_TIMEOUT, error, forward, read_body, upstream_headers
from api_gateway.routing import AwsPassthroughRouter, NaivePrefixRouter, Route, RouteMatcher
from sequoia_common.auth import load_secret

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]


@dataclass
class Edge:
    router: RouteMatcher
    balancer: UpstreamBalancer
    client: httpx.AsyncClient  # one shared pool for every forward and health check
    secret: str


def build_edge(transport: httpx.AsyncBaseTransport | None = None) -> Edge:
    """Bind the strategies named by the environment, once."""
    s = load_settings()
    secret = load_secret()  # refuses to start without a usable JWT_SECRET
    client = httpx.AsyncClient(timeout=UPSTREAM_TIMEOUT, transport=transport)
    # [SWITCH: ROUTER] GATEWAY_ROUTER_STRATEGY=naive_prefix|aws_passthrough
    routers = {"naive_prefix": NaivePrefixRouter, "aws_passthrough": AwsPassthroughRouter}
    if s.router_strategy not in routers:
        raise ValueError(f"unknown GATEWAY_ROUTER_STRATEGY {s.router_strategy!r}")
    router = routers[s.router_strategy]()
    # [SWITCH: LOAD_BALANCER] GATEWAY_LB_STRATEGY=naive_round_robin|aws_alb_passthrough
    if s.lb_strategy == "naive_round_robin":
        balancer = NaiveRoundRobinBalancer(s.upstreams, client)
    elif s.lb_strategy == "aws_alb_passthrough":
        balancer = AwsAlbPassthroughBalancer(s.upstream_url)
    else:
        raise ValueError(f"unknown GATEWAY_LB_STRATEGY {s.lb_strategy!r}")
    return Edge(router, balancer, client, secret)


async def handle(request: Request) -> Response:
    edge: Edge = request.app.state.edge
    route = edge.router.match(request.method, request.url.path)
    if route is None:
        return error(404, "NOT_FOUND", "Not found.")
    if route is Route.HEALTHZ:
        return JSONResponse({"status": "ok"})
    body = await read_body(request)
    if body is None:
        return error(413, "PAYLOAD_TOO_LARGE", "The request body is larger than 100 KB.")
    target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    return await forward(edge.client, edge.balancer, request.method, target,
                         upstream_headers(request, edge.secret), body)


def create_app(edge: Edge | None = None) -> FastAPI:
    """Tests pass a ready Edge; uvicorn gets one built from the environment at start-up."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if edge is None:
            app.state.edge = build_edge()
        await app.state.edge.balancer.start()
        try:
            yield
        finally:
            await app.state.edge.balancer.stop()
            await app.state.edge.client.aclose()

    # No docs or OpenAPI routes: every request goes through the RouteMatcher.
    app = FastAPI(title="api-gateway", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    if edge is not None:
        app.state.edge = edge
    app.add_api_route("/{path:path}", handle, methods=METHODS)
    return app


app = create_app()
