import logging

import httpx
import pytest
from ratelimit_contract import RateLimitStoreContract

from local_cache.main import create_app
from sequoia_common.ratelimit import LocalCacheCounterStore, Rule

BASE = "http://local-cache"


@pytest.fixture
def clock():
    return {"now": 1_700_000_000_000}


@pytest.fixture
def app(clock):
    return create_app(lambda: clock["now"])


def make_store(app) -> LocalCacheCounterStore:
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), timeout=1.0)
    return LocalCacheCounterStore(BASE, client)


class TestLocalCacheCounterStore(RateLimitStoreContract):
    @pytest.fixture
    def store(self, app):
        return make_store(app)

    @pytest.fixture
    def advance(self, clock):
        def advance(ms: int) -> None:
            clock["now"] += ms

        return advance


async def test_two_stores_on_one_app_share_the_limit(app):
    a, b = make_store(app), make_store(app)
    rules = [Rule(4, 60000)]
    results = [(await s.record_and_allow("k", rules)).allowed for s in (a, b, a, b, a, b)]
    assert results == [True, True, True, True, False, False]


async def test_unavailable_service_allows_and_logs_one_error(caplog):
    def refuse(request):
        raise httpx.ConnectError("refused")

    store = LocalCacheCounterStore(BASE, httpx.AsyncClient(transport=httpx.MockTransport(refuse)))
    with caplog.at_level(logging.ERROR):
        for _ in range(5):
            d = await store.record_and_allow("k", [Rule(1, 1000)])
            assert (d.allowed, d.retry_after_ms) == (True, 0)
    assert [r.levelno for r in caplog.records] == [logging.ERROR]


async def test_a_non_200_answer_also_allows(caplog):
    store = LocalCacheCounterStore(BASE, httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    with caplog.at_level(logging.ERROR):
        assert (await store.record_and_allow("k", [Rule(1, 1000)])).allowed
    assert len(caplog.records) == 1


async def test_the_error_log_names_the_exception_type(caplog):
    def silent_timeout(request):
        raise httpx.ReadTimeout("")  # httpx timeouts often carry an empty message

    store = LocalCacheCounterStore(BASE, httpx.AsyncClient(transport=httpx.MockTransport(silent_timeout)))
    with caplog.at_level(logging.ERROR):
        assert (await store.record_and_allow("k", [Rule(1, 1000)])).allowed
    assert "ReadTimeout" in caplog.records[0].getMessage()


async def test_waiting_for_a_free_connection_is_not_a_timeout():
    """P3 eval E1: connect, write and read are bounded by 1 s; the wait for our own pool is not."""
    seen = []

    def service(request):
        seen.append(request.extensions["timeout"])
        return httpx.Response(200, json={"allowed": True, "retry_after_ms": 0})

    store = LocalCacheCounterStore(BASE, httpx.AsyncClient(transport=httpx.MockTransport(service), timeout=1.0))
    await store.record_and_allow("k", [Rule(1, 1000)])
    assert seen == [{"connect": 1.0, "read": 1.0, "write": 1.0, "pool": None}]


@pytest.mark.parametrize("body", [
    {}, {"key": "k"}, {"key": "k", "rules": []}, {"key": "", "rules": [{"limit": 1, "window_ms": 1}]},
    {"key": "k" * 257, "rules": [{"limit": 1, "window_ms": 1}]},
    {"key": "k", "rules": [{"limit": 1, "window_ms": 1}] * 9},
    {"key": "k", "rules": [{"limit": 0, "window_ms": 1}]},
    {"key": "k", "rules": [{"limit": 1, "window_ms": -5}]},
    {"key": "k", "rules": [{"limit": 1.5, "window_ms": 1}]},
    {"key": "k", "rules": [{"limit": "1", "window_ms": 1}]},
])
async def test_bad_input_is_422(app, body):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as c:
        assert (await c.post("/v1/record", json=body)).status_code == 422


async def test_only_healthz_and_record_exist(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as c:
        assert (await c.get("/healthz")).status_code == 200
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert (await c.get(path)).status_code == 404


class FlakyService:
    """A fake local-cache transport: counts requests; fails while `down`, else counts per key like a 1-per-minute limit."""

    def __init__(self):
        self.down = True
        self.requests = 0
        self.seen = 0

    def __call__(self, request):
        self.requests += 1
        if self.down:
            raise httpx.ConnectError("refused")
        self.seen += 1
        allowed = self.seen == 1
        return httpx.Response(200, json={"allowed": allowed, "retry_after_ms": 0 if allowed else 5000})


def flaky_store(service, now):
    client = httpx.AsyncClient(transport=httpx.MockTransport(service))
    return LocalCacheCounterStore(BASE, client, clock=lambda: now["t"])


async def test_after_a_failure_calls_in_the_cool_down_send_no_request():
    service, now = FlakyService(), {"t": 100.0}
    store = flaky_store(service, now)
    for _ in range(20):
        assert (await store.record_and_allow("k", [Rule(1, 1000)])).allowed
        now["t"] += 0.1  # 2 s in total, inside the 5 s cool-down
    assert service.requests == 1


async def test_after_the_cool_down_one_try_recovers_normal_counting():
    service, now = FlakyService(), {"t": 100.0}
    store = flaky_store(service, now)
    await store.record_and_allow("k", [Rule(1, 1000)])
    service.down = False
    now["t"] += LocalCacheCounterStore.COOL_DOWN_S
    rules = [Rule(1, 60000)]
    assert [(await store.record_and_allow("k", rules)).allowed for _ in range(3)] == [True, False, False]
    assert service.requests == 4  # the failed one, then three real calls


async def test_a_failed_retry_starts_a_new_cool_down():
    service, now = FlakyService(), {"t": 100.0}
    store = flaky_store(service, now)
    await store.record_and_allow("k", [Rule(1, 1000)])
    now["t"] += LocalCacheCounterStore.COOL_DOWN_S
    assert (await store.record_and_allow("k", [Rule(1, 1000)])).allowed
    assert service.requests == 2
    now["t"] += LocalCacheCounterStore.COOL_DOWN_S - 0.1
    await store.record_and_allow("k", [Rule(1, 1000)])
    assert service.requests == 2
    now["t"] += 0.1
    await store.record_and_allow("k", [Rule(1, 1000)])
    assert service.requests == 3


async def test_the_error_log_stays_at_most_one_per_10_s_across_cool_downs(caplog):
    service, now = FlakyService(), {"t": 100.0}
    store = flaky_store(service, now)
    with caplog.at_level(logging.ERROR):
        for _ in range(3):  # failures at t=100, 105, 110
            await store.record_and_allow("k", [Rule(1, 1000)])
            now["t"] += LocalCacheCounterStore.COOL_DOWN_S
    assert service.requests == 3
    assert len(caplog.records) == 2  # t=100 and t=110
