"""Contract tests every `RateLimitCounterStore` must pass. Not collected on its own (no `test_` prefix, no `Test` class).

Reuse: subclass `RateLimitStoreContract` in a `test_*.py` module as a class named `Test...`, and give it two fixtures:
- `store`: a fresh, empty `RateLimitCounterStore`;
- `advance`: a sync callable `advance(ms: int) -> None` that moves the clock the store reads forward by `ms`.
"""

import asyncio

from sequoia_common.ratelimit import Policy, Rule


class RateLimitStoreContract:
    async def test_allows_up_to_the_limit_then_refuses_until_the_oldest_leaves(self, store, advance):
        rules = [Rule(3, 1000)]
        for _ in range(3):
            d = await store.record_and_allow("k", rules)
            assert (d.allowed, d.retry_after_ms) == (True, 0)
            advance(100)
        d = await store.record_and_allow("k", rules)  # t=300; the oldest (t=0) leaves at t=1000
        assert (d.allowed, d.retry_after_ms) == (False, 700)

    async def test_recovers_exactly_when_the_window_slides_past(self, store, advance):
        rules = [Rule(2, 1000)]
        assert (await store.record_and_allow("k", rules)).allowed
        advance(400)
        assert (await store.record_and_allow("k", rules)).allowed
        advance(599)  # t=999: the t=0 request is still inside
        d = await store.record_and_allow("k", rules)
        assert (d.allowed, d.retry_after_ms) == (False, 1)
        advance(1)  # t=1000: a request exactly window_ms ago no longer counts
        assert (await store.record_and_allow("k", rules)).allowed
        d = await store.record_and_allow("k", rules)  # t=400 and t=1000 are inside
        assert (d.allowed, d.retry_after_ms) == (False, 400)

    async def test_the_window_boundary_does_not_let_twice_the_limit_through(self, store, advance):
        rules = [Rule(5, 1000)]
        advance(900)
        for _ in range(5):
            assert (await store.record_and_allow("k", rules)).allowed
        advance(200)  # t=1100, past a fixed-window boundary at t=1000
        d = await store.record_and_allow("k", rules)
        assert (d.allowed, d.retry_after_ms) == (False, 800)
        advance(799)
        assert not (await store.record_and_allow("k", rules)).allowed
        advance(1)  # t=1900: all five from t=900 have left
        for _ in range(5):
            assert (await store.record_and_allow("k", rules)).allowed
        assert not (await store.record_and_allow("k", rules)).allowed

    async def test_refused_requests_are_not_recorded(self, store, advance):
        rules = [Rule(3, 1000)]
        for _ in range(3):
            assert (await store.record_and_allow("k", rules)).allowed
        for _ in range(100):
            advance(5)
            assert not (await store.record_and_allow("k", rules)).allowed
        advance(500)  # t=1000: only the three allowed requests ever counted
        for _ in range(3):
            assert (await store.record_and_allow("k", rules)).allowed

    async def test_burst_rule_refuses_while_sustained_has_room(self, store, advance):
        rules = Policy("p", sustained_limit=5, window_seconds=60, burst_limit=2).rules()
        assert (await store.record_and_allow("k", rules)).allowed
        assert (await store.record_and_allow("k", rules)).allowed
        d = await store.record_and_allow("k", rules)
        assert (d.allowed, d.retry_after_ms) == (False, 1000)
        advance(1000)
        assert (await store.record_and_allow("k", rules)).allowed

    async def test_sustained_rule_refuses_while_burst_has_room(self, store, advance):
        rules = Policy("p", sustained_limit=3, window_seconds=60, burst_limit=2).rules()
        assert (await store.record_and_allow("k", rules)).allowed
        assert (await store.record_and_allow("k", rules)).allowed
        advance(1000)
        assert (await store.record_and_allow("k", rules)).allowed
        advance(1000)  # t=2000: burst window empty, sustained has 3 of 3
        d = await store.record_and_allow("k", rules)
        assert (d.allowed, d.retry_after_ms) == (False, 58000)
        advance(58000)  # t=60000: the two from t=0 leave together
        assert (await store.record_and_allow("k", rules)).allowed

    async def test_keys_are_independent(self, store, advance):
        rules = [Rule(1, 1000)]
        assert (await store.record_and_allow("a", rules)).allowed
        assert not (await store.record_and_allow("a", rules)).allowed
        assert (await store.record_and_allow("b", rules)).allowed

    async def test_concurrent_requests_never_exceed_the_limit(self, store, advance):
        rules = [Rule(10, 60000)]
        decisions = await asyncio.gather(*(store.record_and_allow("k", rules) for _ in range(100)))
        assert sum(d.allowed for d in decisions) == 10
