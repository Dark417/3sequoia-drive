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
