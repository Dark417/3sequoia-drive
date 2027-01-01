"""api-gateway rate limiting: policies, keys, 429 (Tasks P3-4, Design Doc 4.9)."""

import logging
import os
import time
from datetime import datetime, timezone

import httpx
import pytest

import local_cache.main
from api_gateway.balancing import NaiveRoundRobinBalancer
from api_gateway.main import Edge, build_edge, create_app
from api_gateway.policy import (DEFAULT_POLICY_FILE, EtcdPolicyAdapter, FilePolicyAdapter, InMemoryPolicyStore,
                                ZookeeperPolicyAdapter)
from api_gateway.ratelimit import too_many
from api_gateway.routing import NaivePrefixRouter
from sequoia_common.auth import issue_token
from sequoia_common.ratelimit import (Decision, InProcessCounterStore, LocalCacheCounterStore, Policy,
                                      RedisCounterStore, load_policy_file, parse_policies)

SECRET = "edge-test-secret-" + "x" * 32
A = "http://replica-a"
TIGHT = {"user": Policy("user", 3, 60, 100), "anonymous": Policy("anonymous", 2, 60, 100)}


class Clock:
    def __init__(self) -> None:
        self.ms = 0

    def __call__(self) -> int:
        return self.ms


class Upstream:
    def __init__(self) -> None:
        self.seen: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path != "/healthz":
            self.seen.append(request)
        return httpx.Response(200, json={"data": {"__typename": "Query"}})


def gateway(upstream, store, policies, peer="10.0.0.1"):
    client = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
    edge = Edge(NaivePrefixRouter(), NaiveRoundRobinBalancer([A], client), client, SECRET, store, policies)
    transport = httpx.ASGITransport(app=create_app(edge), client=(peer, 50000))
    return httpx.AsyncClient(transport=transport, base_url="http://edge")


def bearer(sub: str, secret: str = SECRET) -> dict[str, str]:
    return {"authorization": f"Bearer {issue_token(sub, secret, datetime.now(timezone.utc))}"}


async def ping(gw, headers=None):
    return await gw.post("/graphql", json={"query": "{ __typename }"}, headers=headers or {})


class RecordingStore:
    """Answers allowed and remembers which key and rules were asked about."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, tuple]] = []

    async def record_and_allow(self, key, rules):
        self.asked.append((key, tuple(rules)))
        return Decision(True, 0)


# --- keys ----------------------------------------------------------------------------------------
async def test_a_valid_token_is_counted_per_user_and_anything_else_per_peer_address():
    store, policies = RecordingStore(), InMemoryPolicyStore(TIGHT)
    gw = gateway(Upstream(), store, policies, peer="10.0.0.9")
    await ping(gw, bearer("42"))
    await ping(gw)
    await ping(gw, {"authorization": "Bearer garbage"})
    await ping(gw, bearer("42", secret="another-secret-" + "y" * 32))
    await ping(gw, {"x-forwarded-for": "1.2.3.4"})  # can be forged: ignored
    assert store.asked == [("user:42", TIGHT["user"].rules())] + [("ip:10.0.0.9", TIGHT["anonymous"].rules())] * 4


async def test_healthz_is_never_limited():
    store = RecordingStore()
    gw = gateway(Upstream(), store, InMemoryPolicyStore(TIGHT))
    for _ in range(5):
        assert (await gw.get("/healthz")).status_code == 200
    assert store.asked == []


# --- 429 -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("ms, seconds", [(1, "1"), (999, "1"), (1000, "1"), (1001, "2"), (59_999, "60")])
def test_retry_after_is_whole_seconds_rounded_up(ms, seconds):
    assert too_many(ms).headers["retry-after"] == seconds


async def test_over_the_limit_is_429_in_the_error_shape_and_never_reaches_the_upstream():
    clock, upstream = Clock(), Upstream()
    gw = gateway(upstream, InProcessCounterStore(clock), InMemoryPolicyStore(TIGHT))
    token = bearer("7")
    assert [(await ping(gw, token)).status_code for _ in range(3)] == [200, 200, 200]
    clock.ms = 20_500
    r = await ping(gw, token)
    assert r.status_code == 429
    assert r.json() == {"errors": [{"message": "Too many requests. Please wait a moment and try again.",
                                    "extensions": {"code": "RATE_LIMITED"}}]}
    assert r.headers["content-type"].startswith("application/json")
    assert r.headers["retry-after"] == "40"  # the first request leaves the 60 s window at 60 000 ms: 39.5 s, rounded up
    assert len(upstream.seen) == 3  # the refused one was not forwarded
    assert (await ping(gw)).status_code == 200  # an anonymous visitor is not affected
    clock.ms = 60_000
    assert (await ping(gw, token)).status_code == 200


# --- policies ------------------------------------------------------------------------------------
def test_the_default_policy_file_holds_the_design_doc_table():
    assert load_policy_file(DEFAULT_POLICY_FILE) == {
        "anonymous": Policy("anonymous", 6000, 60, 600),
        "user": Policy("user", 600, 60, 100),
        "login": Policy("login", 10, 60, 10),
    }


@pytest.mark.parametrize("text", [
    "not json", "[]", "{}", '{"user": 5}',
    '{"user": {"sustained_limit": 1, "window_seconds": 60}}',
    '{"user": {"sustained_limit": 1, "window_seconds": 60, "burst_limit": 1, "extra": 1}}',
    '{"user": {"sustained_limit": 0, "window_seconds": 60, "burst_limit": 1}}',
    '{"user": {"sustained_limit": 1.5, "window_seconds": 60, "burst_limit": 1}}',
    '{"user": {"sustained_limit": true, "window_seconds": 60, "burst_limit": 1}}',
])
def test_a_bad_policy_text_is_refused(text):
    with pytest.raises(ValueError):
        parse_policies(text)


def test_replace_swaps_the_whole_set():
    store = InMemoryPolicyStore(TIGHT)
    store.replace({"user": Policy("user", 9, 60, 9)})
    assert store.get("user") == Policy("user", 9, 60, 9)
    with pytest.raises(KeyError):
        store.get("anonymous")


def write(path, user_limit: int) -> None:
    path.write_text('{"user": {"sustained_limit": %d, "window_seconds": 60, "burst_limit": 100}}' % user_limit,
                    encoding="utf-8")


def bump_mtime(path) -> None:
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))  # a fresh mtime even on coarse clocks


def test_a_changed_policy_file_takes_effect_within_3_seconds(tmp_path):
    path, store = tmp_path / "policies.json", InMemoryPolicyStore()
    write(path, 5)
    adapter = FilePolicyAdapter(path)
    adapter.watch(store.replace)
    try:
        assert store.get("user").sustained_limit == 5
        write(path, 50)
        bump_mtime(path)
        deadline = time.monotonic() + 3.0
        while store.get("user").sustained_limit != 50 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert store.get("user").sustained_limit == 50
    finally:
        adapter.close()


def test_a_bad_policy_file_keeps_the_old_policies_and_logs_an_error(tmp_path, caplog):
    path, store = tmp_path / "policies.json", InMemoryPolicyStore()
    write(path, 5)
    adapter = FilePolicyAdapter(path, required=["user"], interval_s=3600)  # the test drives check_once itself
    adapter.watch(store.replace)
    try:
        path.write_text('{"user": {"sustained_limit": ', encoding="utf-8")
        bump_mtime(path)
        with caplog.at_level(logging.ERROR, logger="api_gateway.policy"):
            adapter.check_once()
        assert store.get("user").sustained_limit == 5
        assert any(r.levelno == logging.ERROR for r in caplog.records)
        path.write_text('{"anonymous": {"sustained_limit": 1, "window_seconds": 60, "burst_limit": 1}}',
                        encoding="utf-8")
        bump_mtime(path)
        adapter.check_once()  # valid JSON, but without a policy the gateway needs
        assert store.get("user").sustained_limit == 5
        path.unlink()  # a missing file is bad too
        adapter.check_once()
        assert store.get("user").sustained_limit == 5
        write(path, 7)
        bump_mtime(path)
        adapter.check_once()
        assert store.get("user").sustained_limit == 7  # a good file later is picked up again
    finally:
        adapter.close()


def test_a_policy_file_that_could_not_be_read_is_tried_again(tmp_path, caplog, monkeypatch):
    """Review PR #2 finding 7: a read that failed (file lock, permissions) was remembered as seen and never retried."""
    path, store = tmp_path / "policies.json", InMemoryPolicyStore()
    write(path, 5)
    adapter = FilePolicyAdapter(path, required=["user"], interval_s=3600)
    adapter.watch(store.replace)
    try:
        write(path, 7)
        bump_mtime(path)
        real_load, locked = adapter._load, [True]

        def load():
            if locked[0]:
                raise PermissionError("locked by another process")
            return real_load()

        monkeypatch.setattr(adapter, "_load", load)
        with caplog.at_level(logging.ERROR, logger="api_gateway.policy"):
            adapter.check_once()
            adapter.check_once()
        assert store.get("user").sustained_limit == 5
        assert sum(r.levelno == logging.ERROR for r in caplog.records) == 1  # one line per version, not per poll
        locked[0] = False
        adapter.check_once()  # same mtime and size as when the read failed
        assert store.get("user").sustained_limit == 7
    finally:
        adapter.close()


def test_a_bad_policy_file_at_start_refuses_to_start(tmp_path):
    path = tmp_path / "policies.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        FilePolicyAdapter(path).watch(lambda policies: None)


@pytest.mark.parametrize("adapter", [EtcdPolicyAdapter, ZookeeperPolicyAdapter])
def test_etcd_and_zookeeper_are_ports_for_p8(adapter):
    a = adapter("localhost", 2379)
    assert (a.host, a.port) == ("localhost", 2379)
    with pytest.raises(NotImplementedError, match="P8"):
        a.watch(lambda policies: None)


# --- counter store choice --------------------------------------------------------------------------
def test_the_counter_store_is_chosen_by_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("GATEWAY_UPSTREAMS", A)
    path = tmp_path / "p.json"
    path.write_text('{"user": {"sustained_limit": 5, "window_seconds": 60, "burst_limit": 100},'
                    ' "anonymous": {"sustained_limit": 6, "window_seconds": 60, "burst_limit": 100}}', encoding="utf-8")
    monkeypatch.setenv("GATEWAY_RL_POLICY_FILE", str(path))
    monkeypatch.delenv("GATEWAY_RL_STORE", raising=False)
    monkeypatch.delenv("LOCAL_CACHE_URL", raising=False)
    with pytest.raises(ValueError, match="LOCAL_CACHE_URL"):
        build_edge()  # local_cache is the default and needs its address
    monkeypatch.setenv("LOCAL_CACHE_URL", "http://localhost:9089")
    edge = build_edge()
    assert isinstance(edge.store, LocalCacheCounterStore) and edge.policies.get("user").sustained_limit == 5
    edge.policy_source.close()
    monkeypatch.setenv("GATEWAY_RL_STORE", "in_process")
    edge = build_edge()
    assert isinstance(edge.store, InProcessCounterStore)
    edge.policy_source.close()
    monkeypatch.setenv("GATEWAY_RL_STORE", "memcached")
    with pytest.raises(ValueError, match="GATEWAY_RL_STORE"):
        build_edge()
    monkeypatch.setenv("GATEWAY_RL_STORE", "redis")
    with pytest.raises(ValueError, match="REDIS_URL"):
        build_edge()
    monkeypatch.setenv("REDIS_URL", "redis://localhost:1/0")  # nothing connects before the first request
    edge = build_edge()
    assert isinstance(edge.store, RedisCounterStore) and edge.store.client in edge.other_clients
    edge.policy_source.close()


async def test_two_gateways_sharing_one_local_cache_do_not_double_the_limit():
    clock = Clock()
    cache = local_cache.main.create_app(clock)
    policies, upstream = InMemoryPolicyStore(TIGHT), Upstream()
    gateways = []
    for _ in range(2):
        cache_client = httpx.AsyncClient(transport=httpx.ASGITransport(app=cache), base_url="http://cache")
        gateways.append(gateway(upstream, LocalCacheCounterStore("http://cache", cache_client), policies))
    token = bearer("5")
    codes = [(await ping(gateways[i % 2], token)).status_code for i in range(6)]
    assert codes == [200, 200, 200, 429, 429, 429]  # user limit 3, not 3 per gateway
    assert len(upstream.seen) == 3


async def test_a_local_cache_that_is_down_lets_requests_through():
    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)

    store = LocalCacheCounterStore("http://cache", httpx.AsyncClient(transport=httpx.MockTransport(refuse)))
    gw = gateway(Upstream(), store, InMemoryPolicyStore(TIGHT))
    assert [(await ping(gw, bearer("5"))).status_code for _ in range(5)] == [200] * 5
