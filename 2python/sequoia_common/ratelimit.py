"""Sliding-window rate limiting: rules, the sliding log, the counter store port, and the in-process, local-cache and Redis
stores (Design Doc 4.9)."""

import asyncio
import json
import logging
import threading
import time
import uuid
from bisect import bisect_right, insort
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx
import redis.asyncio as redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

log = logging.getLogger(__name__)

BURST_WINDOW_MS = 1000
DEFAULT_POLICY_FILE = Path(__file__).with_name("policies.json")  # package data; shared by api-gateway and user-service
# Package data too: a copy of infra/redis/record_and_allow.lua, the file 1java loads as well.
REDIS_SCRIPT_FILE = Path(__file__).with_name("record_and_allow.lua")


@dataclass(frozen=True)
class Rule:
    """At most `limit` requests in any window of `window_ms` (left-open, right-closed)."""

    limit: int
    window_ms: int

    def __post_init__(self) -> None:
        if self.limit < 1 or self.window_ms < 1:
            raise ValueError("limit and window_ms must be positive")


@dataclass(frozen=True)
class Decision:
    allowed: bool
    retry_after_ms: int  # 0 when allowed; otherwise the earliest wait (>= 1 ms) after which the request would pass


class SlidingWindowLog:
    """Per-key request timestamps. Pure: the caller passes `now_ms`; not thread-safe on its own."""

    def __init__(self) -> None:
        self._logs: dict[str, tuple[list[int], int]] = {}  # key -> (sorted timestamps, longest window seen)
        self._ops = 0
        self._sweep_at = 64  # calls until the next sweep; fixed when a sweep ends, so new keys cannot push it away

    def record_and_allow(self, key: str, rules: Sequence[Rule], now_ms: int) -> Decision:
        self._sweep(now_ms)
        if not rules:
            return Decision(True, 0)
        longest = max(r.window_ms for r in rules)
        stamps, _ = self._logs.get(key, ([], 0))
        del stamps[: bisect_right(stamps, now_ms - longest)]
        self._logs[key] = (stamps, longest)  # never left empty: an empty log always allows and records below
        retry = 0
        for rule in rules:
            start = bisect_right(stamps, now_ms - rule.window_ms)  # stamps[start:] are inside this window
            count = len(stamps) - start
            if count >= rule.limit:
                # The request passes once count - limit + 1 stamps have left; the last of those leaves at stamp + window.
                leaving = stamps[start + count - rule.limit]
                retry = max(retry, leaving + rule.window_ms - now_ms, 1)
        if retry:
            return Decision(False, retry)
        insort(stamps, now_ms)
        return Decision(True, 0)

    def _sweep(self, now_ms: int) -> None:
        """Every len(keys) calls (the count at the last sweep), drop expired stamps of every key and delete empty
        keys (amortised O(1))."""
        self._ops += 1
        if self._ops < self._sweep_at:
            return
        self._ops = 0
        for key in list(self._logs):
            stamps, longest = self._logs[key]
            del stamps[: bisect_right(stamps, now_ms - longest)]
            if not stamps:
                del self._logs[key]
        self._sweep_at = max(len(self._logs), 64)


class RateLimitCounterStore(Protocol):
    """Where the counters live. Check and record are one atomic step."""

    async def record_and_allow(self, key: str, rules: Sequence[Rule]) -> Decision: ...


class InProcessCounterStore:
    """A lock around a `SlidingWindowLog` in this process. `clock` returns the current time in ms."""

    def __init__(self, clock: Callable[[], int]) -> None:
        self._clock = clock
        self._log = SlidingWindowLog()
        self._lock = threading.Lock()  # the critical section never awaits, so a thread lock also covers coroutines

    async def record_and_allow(self, key: str, rules: Sequence[Rule]) -> Decision:
        with self._lock:
            return self._log.record_and_allow(key, rules, self._clock())


class _FailOpenCounterStore:
    """Counters in another process, asked by `_ask`. Any failure allows the request (fail open), logs an ERROR at most every 10 s,
    and starts a cool-down: calls during it are allowed without a request. After it one call probes; the others are
    allowed until the probe has answered. `clock` returns seconds (monotonic)."""

    LOG_EVERY_S = 10.0
    COOL_DOWN_S = 5.0
    MAX_CONCURRENT = 10  # calls in flight; the rest wait here, so they can see a cool-down that opened meanwhile
    NAME: str  # of the other process, for the log

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._last_logged: float | None = None
        self._retry_at: float | None = None  # set by a failure: no request before this time; None again after a success
        self._probing = False
        self._failures = 0  # failures so far: a success ends the cool-down only if none happened after its request left
        self._slots = asyncio.Semaphore(self.MAX_CONCURRENT)

    async def record_and_allow(self, key: str, rules: Sequence[Rule]) -> Decision:
        if self._cooling():
            return Decision(True, 0)
        async with self._slots:
            if self._cooling():  # a call ahead of this one failed while it waited
                return Decision(True, 0)
            probe = self._retry_at is not None  # the cool-down is over and nothing has succeeded since
            if probe and self._probing:
                return Decision(True, 0)
            self._probing = probe
            try:
                return await self._call(key, rules)
            finally:
                if probe:
                    self._probing = False

    def _cooling(self) -> bool:
        return self._retry_at is not None and self._clock() < self._retry_at

    async def _call(self, key: str, rules: Sequence[Rule]) -> Decision:
        failures_before = self._failures
        try:
            decision = await self._ask(key, rules)
        except Exception as e:  # connect error, timeout, bad status, bad body
            now = self._clock()
            self._failures += 1
            self._retry_at = now + self.COOL_DOWN_S
            if self._last_logged is None or now - self._last_logged >= self.LOG_EVERY_S:
                self._last_logged = now
                log.error("%s unavailable, allowing the request: %s: %s", self.NAME, type(e).__name__, e)
            return Decision(True, 0)
        if self._failures == failures_before:  # an older call's late success must not end a newer cool-down
            self._retry_at = None
        return decision


class LocalCacheCounterStore(_FailOpenCounterStore):
    """Counts in the `local-cache` service; fails open."""

    NAME = "local-cache"
    # 1 s to connect, send and answer; waiting for a free connection in our own pool is not a local-cache failure.
    CALL_TIMEOUT = httpx.Timeout(1.0, pool=None)

    def __init__(self, base_url: str, client: httpx.AsyncClient | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(clock)
        self._url = base_url.rstrip("/") + "/v1/record"
        self._client = client or httpx.AsyncClient(timeout=1.0)

    async def _ask(self, key: str, rules: Sequence[Rule]) -> Decision:
        body = {"key": key, "rules": [{"limit": r.limit, "window_ms": r.window_ms} for r in rules]}
        r = await self._client.post(self._url, json=body, timeout=self.CALL_TIMEOUT)
        if r.status_code != 200:
            raise RuntimeError(f"local-cache answered {r.status_code}")
        data = r.json()
        return Decision(bool(data["allowed"]), int(data["retry_after_ms"]))


class RedisCounterStore(_FailOpenCounterStore):
    """Counts in Redis: one sorted set per key, checked and recorded by one Lua script; fails open.

    The time is the Redis server's, so every gateway counts on one clock; `now_ms` replaces it (tests). `clock` is only
    for the cool-down. No retries: a script that ran but whose answer got lost would record the request twice."""

    NAME = "Redis"

    def __init__(self, url: str, prefix: str = "rl:", now_ms: Callable[[], int] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(clock)
        self.client = redis.Redis.from_url(url, socket_connect_timeout=1.0, socket_timeout=1.0,
                                           retry=Retry(NoBackoff(), 0))  # the owner closes it
        self._script = self.client.register_script(REDIS_SCRIPT_FILE.read_text(encoding="utf-8"))
        self._prefix = prefix
        self._now_ms = now_ms

    async def record_and_allow(self, key: str, rules: Sequence[Rule]) -> Decision:
        if not rules:
            return Decision(True, 0)
        return await super().record_and_allow(key, rules)

    async def _ask(self, key: str, rules: Sequence[Rule]) -> Decision:
        args = ["" if self._now_ms is None else self._now_ms(), uuid.uuid4().hex]
        for r in rules:
            args += [r.limit, r.window_ms]
        allowed, retry_after_ms = await self._script(keys=[self._prefix + key], args=args)
        return Decision(bool(allowed), int(retry_after_ms))


@dataclass(frozen=True)
class Policy:
    name: str
    sustained_limit: int
    window_seconds: int
    burst_limit: int

    def rules(self) -> tuple[Rule, Rule]:
        """The sustained rule and the 1-second burst rule."""
        return Rule(self.sustained_limit, self.window_seconds * 1000), Rule(self.burst_limit, BURST_WINDOW_MS)


_POLICY_FIELDS = ("sustained_limit", "window_seconds", "burst_limit")


def parse_policies(text: str) -> dict[str, Policy]:
    """`{"<name>": {"sustained_limit": n, "window_seconds": n, "burst_limit": n}, ...}`; ValueError if anything is off."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"policy file is not JSON: {e}") from e
    if not isinstance(data, dict) or not data:
        raise ValueError("policy file must be a non-empty JSON object")
    policies = {}
    for name, fields in data.items():
        if not isinstance(fields, dict) or set(fields) != set(_POLICY_FIELDS):
            raise ValueError(f"policy {name!r} must have exactly {', '.join(_POLICY_FIELDS)}")
        values = [fields[f] for f in _POLICY_FIELDS]
        if any(type(v) is not int or v < 1 for v in values):
            raise ValueError(f"policy {name!r}: every value must be a positive integer")
        policies[name] = Policy(name, *values)
    return policies


def load_policy_file(path: str | Path) -> dict[str, Policy]:
    """Read and parse a policy file (shared by api-gateway and user-service)."""
    return parse_policies(Path(path).read_text(encoding="utf-8"))
