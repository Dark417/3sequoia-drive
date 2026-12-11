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


async def test_fail_closed_mode_raises_instead_of_allowing():
    from sequoia_common.ratelimit import CounterStoreUnavailable

    def refuse(request):
        raise httpx.ConnectError("refused")

    store = LocalCacheCounterStore(BASE, httpx.AsyncClient(transport=httpx.MockTransport(refuse)), fail_open=False)
    with pytest.raises(CounterStoreUnavailable):
        await store.record_and_allow("k", [Rule(1, 1000)])


class _Refusing:
    """A transport that refuses until `up` is set; counts every HTTP call it sees (P3-10)."""

    def __init__(self):
        self.calls = 0
        self.up = False

    def __call__(self, request):
        self.calls += 1
        if not self.up:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"allowed": True, "retry_after_ms": 0})


@pytest.mark.parametrize("fail_open", [True, False])
async def test_after_one_failure_no_http_until_retry_after_then_one_try_then_normal(fail_open):
    from sequoia_common.ratelimit import CounterStoreUnavailable

    t = {"now": 100.0}
    net = _Refusing()
    store = LocalCacheCounterStore(BASE, httpx.AsyncClient(transport=httpx.MockTransport(net)), fail_open=fail_open,
                                   retry_after_seconds=5.0, clock=lambda: t["now"])

    async def call():
        if fail_open:
            d = await store.record_and_allow("k", [Rule(1, 1000)])
            assert (d.allowed, d.retry_after_ms) == (True, 0)
        else:
            with pytest.raises(CounterStoreUnavailable):
                await store.record_and_allow("k", [Rule(1, 1000)])

    await call()
    assert net.calls == 1
    t["now"] += 4.9
    await call()  # inside retry_after_seconds: no HTTP
    assert net.calls == 1
    t["now"] += 0.2
    await call()  # past it: one try, which fails again and opens a new 5 s
    assert net.calls == 2
    t["now"] += 1.0
    await call()
    assert net.calls == 2
    net.up = True
    t["now"] += 5.0
    assert (await store.record_and_allow("k", [Rule(1, 1000)])).allowed  # the try succeeds
    assert net.calls == 3
    await store.record_and_allow("k", [Rule(1, 1000)])  # back to normal: every call asks
    assert net.calls == 4


async def test_fallback_keeps_counting_in_process_without_asking_the_hung_primary_each_time():
    from sequoia_common.ratelimit import FallbackCounterStore, InProcessCounterStore

    t = {"now": 100.0}
    net = _Refusing()
    primary = LocalCacheCounterStore(BASE, httpx.AsyncClient(transport=httpx.MockTransport(net)), fail_open=False,
                                     clock=lambda: t["now"])
    store = FallbackCounterStore(primary, InProcessCounterStore(lambda: int(t["now"] * 1000)))
    results = [(await store.record_and_allow("k", [Rule(3, 60000)])).allowed for _ in range(5)]
    assert results == [True, True, True, False, False]
    assert net.calls == 1
