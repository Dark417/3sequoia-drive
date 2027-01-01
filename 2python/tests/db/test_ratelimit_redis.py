"""P8: RedisCounterStore against a real Redis (REDIS_URL), the same contract as the other stores.

Needs a Redis server, so it is not part of `verify.py logic`: `python -m pytest 2python/tests/db -q`. Every key has a
random prefix of this test; only those are deleted, and the database is never flushed."""
import os
import pathlib
import sys
import uuid

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "unit"))
from ratelimit_contract import RateLimitStoreContract  # noqa: E402

from sequoia_common.ratelimit import RedisCounterStore, Rule  # noqa: E402

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/15")  # Tasks 13.1


@pytest.fixture
def clock():
    return {"now": 1_700_000_000_000}


@pytest.fixture
async def make_store():
    """Stores on one prefix of this test. An unreachable Redis fails the test here: the store itself would allow."""
    prefix = f"test:{uuid.uuid4().hex}:"
    stores = []

    def make(now_ms=None) -> RedisCounterStore:
        stores.append(RedisCounterStore(REDIS_URL, prefix=prefix, now_ms=now_ms))
        return stores[-1]

    probe = make()
    await probe.client.ping()
    yield make
    async for key in probe.client.scan_iter(match=prefix + "*"):
        await probe.client.delete(key)
    for store in stores:
        await store.client.aclose()


class TestRedisCounterStore(RateLimitStoreContract):
    @pytest.fixture
    def store(self, make_store, clock):
        return make_store(lambda: clock["now"])

    @pytest.fixture
    def advance(self, clock):
        def advance(ms: int) -> None:
            clock["now"] += ms

        return advance


async def test_two_stores_count_together_on_the_clock_of_redis(make_store):
    a, b = make_store(), make_store()
    rules = [Rule(4, 60000), Rule(10, 1000)]
    decisions = [await s.record_and_allow("k", rules) for s in (a, b, a, b, a, b)]
    assert [d.allowed for d in decisions] == [True, True, True, True, False, False]
    assert all(50000 < d.retry_after_ms <= 60000 for d in decisions[4:])
    key = a._prefix + "k"
    assert await a.client.zcard(key) == 4  # requests of the same millisecond are all there; refused ones are not
    assert 0 < await a.client.pttl(key) <= 60000
