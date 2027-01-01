"""RedisCounterStore without a Redis server: fail open, the cool-down, and the shared script. The contract runs against a
real Redis in tests/db/test_ratelimit_redis.py."""
import logging
import pathlib

import httpx

from sequoia_common.ratelimit import REDIS_SCRIPT_FILE, RedisCounterStore, Rule
from user_service.main import build_login_store

SHARED_SCRIPT = pathlib.Path(__file__).resolve().parents[3] / "infra" / "redis" / "record_and_allow.lua"
NOWHERE = "redis://127.0.0.1:1/0"  # nothing listens on port 1


def test_the_packaged_script_is_the_shared_one():
    assert REDIS_SCRIPT_FILE.read_bytes() == SHARED_SCRIPT.read_bytes()


async def test_unreachable_redis_allows_logs_one_error_and_cools_down(caplog):
    now = {"t": 100.0}
    store = RedisCounterStore(NOWHERE, clock=lambda: now["t"])
    calls = []
    script = store._script

    async def counting(**kwargs):
        calls.append(kwargs)
        return await script(**kwargs)

    store._script = counting
    rules = [Rule(1, 60000)]
    with caplog.at_level(logging.ERROR):
        for _ in range(3):
            d = await store.record_and_allow("k", rules)
            assert (d.allowed, d.retry_after_ms) == (True, 0)
    assert len(calls) == 1  # the other two were inside the cool-down
    assert [r.getMessage() for r in caplog.records if "Redis unavailable" in r.getMessage()] == [caplog.records[-1].getMessage()]
    now["t"] += RedisCounterStore.COOL_DOWN_S
    assert (await store.record_and_allow("k", rules)).allowed
    assert len(calls) == 2
    await store.client.aclose()


async def test_the_login_counter_is_in_redis_when_redis_url_is_set(monkeypatch):
    monkeypatch.setenv("REDIS_URL", NOWHERE)
    monkeypatch.setenv("LOCAL_CACHE_URL", "http://localhost:9089")
    async with httpx.AsyncClient() as client:
        store = build_login_store(client)
    assert isinstance(store, RedisCounterStore)
    await store.client.aclose()
