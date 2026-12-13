"""api-gateway: routing, balancing, identity at the edge, forwarding (Tasks P3-3, Design Doc 4.9)."""

from datetime import datetime, timezone

import httpx
import pytest

from api_gateway.balancing import AwsAlbPassthroughBalancer, NaiveRoundRobinBalancer
from api_gateway.main import Edge, build_edge, create_app, handle
from api_gateway.policy import DEFAULT_POLICY_FILE, InMemoryPolicyStore
from api_gateway.routing import AwsPassthroughRouter, NaivePrefixRouter, Route
from sequoia_common.auth import issue_token
from sequoia_common.ratelimit import InProcessCounterStore, load_policy_file

SECRET = "edge-test-secret-" + "x" * 32
A, B = "http://replica-a", "http://replica-b"


class Upstreams:
    """Fake replicas behind an httpx.MockTransport. `down` replicas refuse connections."""

    def __init__(self):
        self.down: set[str] = set()
        self.seen: list[httpx.Request] = []
        self.fail: Exception | None = None  # raised for a /graphql call that did reach the replica

    def __call__(self, request: httpx.Request) -> httpx.Response:
        base = f"{request.url.scheme}://{request.url.host}"
        if base in self.down:
            raise httpx.ConnectError("connection refused", request=request)
        if request.url.path == "/healthz":
            return httpx.Response(200, json={"ok": True})
        self.seen.append(request)
        if self.fail:
            raise self.fail
        return httpx.Response(207, content=b'{"data":{"from":"%s"}}' % base.encode(),
                              headers={"content-type": "application/graphql-response+json", "x-secret": "no"})


@pytest.fixture
def upstreams():
    return Upstreams()


def make(upstreams, balancer_for=lambda client: NaiveRoundRobinBalancer([A, B], client), router=None):
    client = httpx.AsyncClient(transport=httpx.MockTransport(upstreams))
    edge = Edge(router or NaivePrefixRouter(), balancer_for(client), client, SECRET,
                InProcessCounterStore(lambda: 0), InMemoryPolicyStore(load_policy_file(DEFAULT_POLICY_FILE)))
    app = create_app(edge)
    return edge, httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://edge")


async def ping(gw, **kw):
    return await gw.post("/graphql", json={"query": "{ __typename }"}, **kw)


# --- routers -----------------------------------------------------------------------------------
def test_naive_prefix_router_serves_only_its_table():
    r = NaivePrefixRouter()
    assert r.match("POST", "/graphql") is Route.PROXY
    assert r.match("GET", "/healthz") is Route.HEALTHZ
    for method, path in [("GET", "/graphql"), ("POST", "/healthz"), ("POST", "/graphql/extra"), ("GET", "/"),
                         ("GET", "/docs"), ("PUT", "/graphql")]:
        assert r.match(method, path) is None


def test_aws_passthrough_router_forwards_everything():
    r = AwsPassthroughRouter()
    assert {r.match(m, p) for m, p in [("GET", "/anything"), ("POST", "/graphql"), ("GET", "/healthz")]} == {Route.PROXY}


async def test_unknown_routes_are_404_in_the_error_shape(upstreams):
    _, gw = make(upstreams)
    r = await gw.get("/graphql")
    assert r.status_code == 404 and r.json()["errors"][0]["extensions"]["code"] == "NOT_FOUND"
    assert r.headers["content-type"].startswith("application/json")
    assert (await gw.get("/healthz")).status_code == 200
    assert upstreams.seen == []


@pytest.mark.parametrize("method", ["TRACE", "FOO", "HEAD", "CONNECT"])
async def test_every_method_outside_the_route_table_gets_the_same_404(upstreams, method):
    _, gw = make(upstreams)
    expected = await gw.get("/graphql")
    r = await gw.request(method, "/graphql")
    assert r.status_code == expected.status_code == 404
    assert "detail" not in r.text and r.headers["content-type"].startswith("application/json")
    if method != "HEAD":
        assert r.json() == expected.json()
    assert upstreams.seen == []


# --- balancers -----------------------------------------------------------------------------------
async def test_round_robin_is_strict_and_health_checks_do_not_take_a_turn(upstreams):
    b = NaiveRoundRobinBalancer([A, B], httpx.AsyncClient(transport=httpx.MockTransport(upstreams)))
    assert b.pick() == A
    await b.check_once()
    assert [b.pick() for _ in range(5)] == [B, A, B, A, B]
    b.mark_down(B)
    assert [b.pick() for _ in range(3)] == [A, A, A]
    assert b.pick(exclude=A) is None
    await b.check_once()  # B answers its health check again
    assert {b.pick(), b.pick()} == {A, B}


async def test_round_robin_health_check_marks_down_and_restores(upstreams):
    b = NaiveRoundRobinBalancer([A, B], httpx.AsyncClient(transport=httpx.MockTransport(upstreams)))
    upstreams.down.add(A)
    await b.check_once()
    assert [b.pick() for _ in range(3)] == [B, B, B]
    upstreams.down.clear()
    await b.check_once()
    assert sorted(b.pick() for _ in range(2)) == [A, B]


def test_alb_passthrough_balancer_has_one_address():
    b = AwsAlbPassthroughBalancer(A)
    b.mark_down(A)  # the ALB does the health checks, not us
    assert [b.pick() for _ in range(3)] == [A, A, A]
    assert b.pick(exclude=A) is None
    with pytest.raises(ValueError):
        AwsAlbPassthroughBalancer(None)


async def test_requests_alternate_between_two_replicas(upstreams):
    _, gw = make(upstreams)
    seen = [(await ping(gw)).headers["x-upstream"] for _ in range(10)]
    assert seen == [A, B] * 5


# --- switching strategies by environment ----------------------------------------------------------
async def test_switching_the_environment_keeps_the_same_handler(upstreams, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("GATEWAY_UPSTREAMS", f"{A},{B}")
    monkeypatch.setenv("GATEWAY_UPSTREAM_URL", A)
    monkeypatch.setenv("GATEWAY_RL_STORE", "in_process")
    apps = []
    for router, lb in [("naive_prefix", "naive_round_robin"), ("aws_passthrough", "aws_alb_passthrough")]:
        monkeypatch.setenv("GATEWAY_ROUTER_STRATEGY", router)
        monkeypatch.setenv("GATEWAY_LB_STRATEGY", lb)
        edge = build_edge(transport=httpx.MockTransport(upstreams))
        apps.append((edge, create_app(edge)))
    (naive, naive_app), (aws, aws_app) = apps
    assert isinstance(naive.router, NaivePrefixRouter) and isinstance(naive.balancer, NaiveRoundRobinBalancer)
    assert isinstance(aws.router, AwsPassthroughRouter) and isinstance(aws.balancer, AwsAlbPassthroughBalancer)
    assert {route.endpoint for app in (naive_app, aws_app) for route in app.routes} == {handle}
    for app in (naive_app, aws_app):
        gw = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://edge")
        assert (await ping(gw)).status_code == 207
    gw = httpx.AsyncClient(transport=httpx.ASGITransport(app=aws_app), base_url="http://edge")
    assert (await gw.get("/other/path?x=1")).headers["x-upstream"] == A  # no route table in dev
    assert upstreams.seen[-1].url.path == "/other/path" and upstreams.seen[-1].url.query == b"x=1"


def test_forwards_health_checks_and_counter_calls_use_separate_pools(monkeypatch):
    """P3 eval E1: a crowd of forwards must not make counter calls or health checks wait for a connection."""
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("GATEWAY_UPSTREAMS", f"{A},{B}")
    monkeypatch.setenv("GATEWAY_LB_STRATEGY", "naive_round_robin")
    monkeypatch.setenv("GATEWAY_RL_STORE", "local_cache")
    monkeypatch.setenv("LOCAL_CACHE_URL", "http://localhost:9089")
    edge = build_edge()
    edge.policy_source.close()
    pools = {id(edge.client), id(edge.balancer._client), id(edge.store._client)}
    assert len(pools) == 3
    assert {id(c) for c in edge.other_clients} == pools - {id(edge.client)}  # closed at shutdown too


def test_unknown_strategies_refuse_to_start(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("GATEWAY_UPSTREAMS", A)
    monkeypatch.setenv("GATEWAY_LB_STRATEGY", "random")
    with pytest.raises(ValueError, match="GATEWAY_LB_STRATEGY"):
        build_edge()
    monkeypatch.setenv("GATEWAY_LB_STRATEGY", "naive_round_robin")
    monkeypatch.setenv("GATEWAY_ROUTER_STRATEGY", "regex")
    with pytest.raises(ValueError, match="GATEWAY_ROUTER_STRATEGY"):
        build_edge()


# --- failures ------------------------------------------------------------------------------------
async def test_an_unreachable_replica_is_retried_once_elsewhere_then_skipped(upstreams):
    edge, gw = make(upstreams)
    upstreams.down.add(A)
    r = await ping(gw)
    assert r.status_code == 207 and r.headers["x-upstream"] == B  # this request still worked
    assert {(await ping(gw)).headers["x-upstream"] for _ in range(4)} == {B}  # A is not chosen again
    upstreams.down.clear()
    await edge.balancer.check_once()
    assert sorted([(await ping(gw)).headers["x-upstream"] for _ in range(2)]) == [A, B]


async def test_a_dropped_connection_after_sending_is_not_retried(upstreams):
    _, gw = make(upstreams)
    upstreams.fail = httpx.RemoteProtocolError("server disconnected without sending a response")
    r = await ping(gw)
    assert r.status_code == 502 and r.json()["errors"][0]["extensions"]["code"] == "UPSTREAM_ERROR"
    assert len(upstreams.seen) == 1


async def test_a_slow_upstream_is_504(upstreams):
    _, gw = make(upstreams)
    upstreams.fail = httpx.ReadTimeout("no answer")
    r = await ping(gw)
    assert r.status_code == 504 and r.json()["errors"][0]["extensions"]["code"] == "UPSTREAM_TIMEOUT"
    assert len(upstreams.seen) == 1


async def test_no_healthy_upstream_is_503(upstreams):
    edge, gw = make(upstreams)
    upstreams.down.update({A, B})
    r = await ping(gw)
    assert r.status_code == 503 and r.json()["errors"][0]["extensions"]["code"] == "UPSTREAM_UNAVAILABLE"
    await edge.balancer.check_once()
    assert (await ping(gw)).status_code == 503
    _, gw = make(upstreams, balancer_for=lambda client: AwsAlbPassthroughBalancer(A))
    assert (await ping(gw)).status_code == 503


# --- what goes through ---------------------------------------------------------------------------
async def test_the_answer_comes_back_unchanged_with_the_replica_named(upstreams):
    _, gw = make(upstreams)
    r = await ping(gw)
    assert r.status_code == 207 and r.content == b'{"data":{"from":"http://replica-a"}}'
    assert r.headers["content-type"] == "application/graphql-response+json"
    assert r.headers["x-upstream"] == A and "x-secret" not in r.headers


async def test_only_listed_headers_go_upstream_and_a_request_id_is_added(upstreams):
    _, gw = make(upstreams)
    await ping(gw, headers={"accept": "application/json", "cookie": "s=1", "x-forwarded-for": "1.2.3.4"})
    sent = upstreams.seen[-1].headers
    assert sent["content-type"] == "application/json" and sent["accept"] == "application/json"
    assert "cookie" not in sent and "x-forwarded-for" not in sent and "authorization" not in sent
    assert len(sent["x-request-id"]) >= 16
    await ping(gw, headers={"x-request-id": "abc-123"})
    assert upstreams.seen[-1].headers["x-request-id"] == "abc-123"
    assert upstreams.seen[-1].content == b'{"query":"{ __typename }"}'


async def test_non_ascii_header_values_are_not_passed_on(upstreams):
    """Review PR #2 finding 5: httpx refuses a non-ASCII header value, which was an unhandled 500."""
    _, gw = make(upstreams)
    r = await gw.post("/graphql", content=b'{"query":"{ __typename }"}',
                      headers=[(b"content-type", b"application/json"), (b"accept", b"caf\xe9/json"),
                               (b"x-request-id", b"caf\xe9")])
    assert r.status_code == 207
    sent = upstreams.seen[-1].headers
    assert sent["content-type"] == "application/json" and sent["accept"] == "*/*"  # httpx's default, ours was dropped
    assert sent["x-request-id"].isascii() and len(sent["x-request-id"]) >= 16  # a new id


async def test_a_valid_token_goes_on_unchanged_and_a_bad_one_is_removed(upstreams):
    _, gw = make(upstreams)
    good = issue_token("7", SECRET, datetime.now(timezone.utc))
    await ping(gw, headers={"authorization": f"Bearer {good}"})
    assert upstreams.seen[-1].headers["authorization"] == f"Bearer {good}"
    other = issue_token("7", "another-secret-" + "y" * 32, datetime.now(timezone.utc))
    for bad in ["Bearer garbage", f"Bearer {other}", good, "Basic dXNlcjpwYXNz", f"Bearer {good[:-3]}AAA"]:
        r = await ping(gw, headers={"authorization": bad})
        assert r.status_code == 207 and "authorization" not in upstreams.seen[-1].headers, bad


async def test_a_declared_length_over_100_kb_is_413_without_reading_the_body(upstreams):
    _, gw = make(upstreams)
    consumed = []

    async def body():  # a client that declares 200000 bytes and then sends nothing more
        consumed.append(1)
        yield b"{"
        raise AssertionError("the body must not be read")

    h = {"content-type": "application/json", "content-length": "200000"}
    r = await gw.post("/graphql", content=body(), headers=h)
    assert r.status_code == 413 and r.json()["errors"][0]["extensions"]["code"] == "PAYLOAD_TOO_LARGE"
    assert upstreams.seen == []
    for bad in ["-1", "abc", "1e5", "+5", " 5"]:
        r = await gw.post("/graphql", content=b"{}", headers={"content-length": bad})
        assert r.status_code < 500, bad


async def test_bodies_over_100_kb_are_413_and_not_forwarded(upstreams):
    _, gw = make(upstreams)
    r = await gw.post("/graphql", content=b"x" * (100 * 1024 + 1), headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["errors"][0]["extensions"]["code"] == "PAYLOAD_TOO_LARGE"
    assert upstreams.seen == []
    r = await gw.post("/graphql", content=b"x" * (100 * 1024), headers={"content-type": "application/json"})
    assert r.status_code == 207
