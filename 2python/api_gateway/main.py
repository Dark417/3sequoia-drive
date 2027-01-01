"""api-gateway: route, size, identity, rate limit, then forward to a graphql-gateway replica (Design Doc 4.9).

The handler knows only the RouteMatcher, UpstreamBalancer, RateLimitCounterStore and PolicyProvider interfaces;
the implementations are bound once at start-up from the environment.
"""

import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from sequoia_common.compat import remember_missing_sniffio

remember_missing_sniffio()  # before httpx is imported

import httpx  # noqa: E402
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.routing import Route as StarletteRoute

from api_gateway.balancing import AwsAlbPassthroughBalancer, NaiveRoundRobinBalancer, UpstreamBalancer
from api_gateway.config import load_settings
from api_gateway.policy import DEFAULT_POLICY_FILE, FilePolicyAdapter, InMemoryPolicyStore, PolicyProvider
from api_gateway.proxy import MAX_BODY_BYTES, UPSTREAM_TIMEOUT, error, forward, read_body, token_subject, upstream_headers
from api_gateway.ratelimit import refuse_if_limited
from api_gateway.routing import AwsPassthroughRouter, NaivePrefixRouter, Route, RouteMatcher
from sequoia_common.auth import load_secret
from sequoia_common.ratelimit import InProcessCounterStore, LocalCacheCounterStore, RateLimitCounterStore, RedisCounterStore

@dataclass
class Edge:
    router: RouteMatcher
    balancer: UpstreamBalancer
    client: httpx.AsyncClient  # the pool for forwards only
    secret: str
    store: RateLimitCounterStore
    policies: PolicyProvider
    policy_source: FilePolicyAdapter | None = None  # closed at shutdown; tests pass policies directly
    other_clients: list = field(default_factory=list)  # health checks, counter calls; closed at shutdown


def build_edge(transport: httpx.AsyncBaseTransport | None = None) -> Edge:
    """Bind the strategies named by the environment, once."""
    s = load_settings()
    secret = load_secret()  # refuses to start without a usable JWT_SECRET
    # Forwards, health checks and counter calls each get their own pool, so a crowd of forwards cannot starve the
    # other two (P3 eval E1). Keep-alive covers the whole pool: no connection is closed just to be opened again.
    # Counter calls take about 1 ms: 10 connections serve more of them per second than 100 (measured, P3-9).
    client = httpx.AsyncClient(timeout=UPSTREAM_TIMEOUT, limits=httpx.Limits(max_connections=100, max_keepalive_connections=100),
                               transport=transport)
    health_client = httpx.AsyncClient(transport=transport)
    cache_client = httpx.AsyncClient(limits=httpx.Limits(max_connections=10, max_keepalive_connections=10), transport=transport)
    # [SWITCH: ROUTER] GATEWAY_ROUTER_STRATEGY=naive_prefix|aws_passthrough
    routers = {"naive_prefix": NaivePrefixRouter, "aws_passthrough": AwsPassthroughRouter}
    if s.router_strategy not in routers:
        raise ValueError(f"unknown GATEWAY_ROUTER_STRATEGY {s.router_strategy!r}")
    router = routers[s.router_strategy]()
    # [SWITCH: LOAD_BALANCER] GATEWAY_LB_STRATEGY=naive_round_robin|aws_alb_passthrough
    if s.lb_strategy == "naive_round_robin":
        balancer = NaiveRoundRobinBalancer(s.upstreams, health_client)
    elif s.lb_strategy == "aws_alb_passthrough":
        balancer = AwsAlbPassthroughBalancer(s.upstream_url)
    else:
        raise ValueError(f"unknown GATEWAY_LB_STRATEGY {s.lb_strategy!r}")
    # [SWITCH: RATE_LIMIT_STORE] GATEWAY_RL_STORE=local_cache|redis|in_process
    other_clients = [health_client, cache_client]
    if s.rl_store == "local_cache":
        if not s.local_cache_url:
            raise ValueError("GATEWAY_RL_STORE=local_cache needs LOCAL_CACHE_URL")
        store = LocalCacheCounterStore(s.local_cache_url, cache_client)
    elif s.rl_store == "redis":
        if not s.redis_url:
            raise ValueError("GATEWAY_RL_STORE=redis needs REDIS_URL")
        store = RedisCounterStore(s.redis_url)
        other_clients.append(store.client)
    elif s.rl_store == "in_process":
        store = InProcessCounterStore(lambda: time.monotonic_ns() // 1_000_000)
    else:
        raise ValueError(f"unknown GATEWAY_RL_STORE {s.rl_store!r}")
    # Policies: local reads a file; EtcdPolicyAdapter / ZookeeperPolicyAdapter are wired in P8
    policies = InMemoryPolicyStore()
    source = FilePolicyAdapter(s.policy_file or DEFAULT_POLICY_FILE, required=("anonymous", "user"))
    source.watch(policies.replace)
    return Edge(router, balancer, client, secret, store, policies, source, other_clients)


async def handle(request: Request) -> Response:
    edge: Edge = request.app.state.edge
    route = edge.router.match(request.method, request.url.path)
    if route is None:
        return error(404, "NOT_FOUND", "Not found.")
    if route is Route.HEALTHZ:
        return JSONResponse({"status": "ok"})
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        return error(413, "PAYLOAD_TOO_LARGE", "The request body is larger than 100 KB.")
    body = await read_body(request)
    if body is None:
        return error(413, "PAYLOAD_TOO_LARGE", "The request body is larger than 100 KB.")
    sub = token_subject(request, edge.secret)
    refused = await refuse_if_limited(edge.store, edge.policies, sub, request)
    if refused is not None:
        return refused
    target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    return await forward(edge.client, edge.balancer, request.method, target,
                         upstream_headers(request, sub), body)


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
            for c in (app.state.edge.client, *app.state.edge.other_clients):
                await c.aclose()
            if app.state.edge.policy_source is not None:
                app.state.edge.policy_source.close()

    # No docs or OpenAPI routes: every request goes through the RouteMatcher.
    app = FastAPI(title="api-gateway", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    if edge is not None:
        app.state.edge = edge
    # methods=None: any method, even TRACE or a made-up one, reaches the RouteMatcher.
    route = StarletteRoute("/{path:path}", handle)
    route.methods = None
    app.router.routes.append(route)
    return app


app = create_app()
