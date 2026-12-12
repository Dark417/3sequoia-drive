import pytest
from ratelimit_contract import RateLimitStoreContract

from sequoia_common.ratelimit import InProcessCounterStore


class TestInProcessCounterStore(RateLimitStoreContract):
    @pytest.fixture
    def clock(self):
        return {"now": 1_700_000_000_000}

    @pytest.fixture
    def store(self, clock):
        return InProcessCounterStore(lambda: clock["now"])

    @pytest.fixture
    def advance(self, clock):
        def advance(ms: int) -> None:
            clock["now"] += ms

        return advance
