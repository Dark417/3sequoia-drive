"""Sliding-window rate limiting: rules, the sliding log, the counter store port, the in-process store (Design Doc 4.9)."""

import json
import logging
import threading
import time
from bisect import bisect_right, insort
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx

log = logging.getLogger(__name__)

BURST_WINDOW_MS = 1000
DEFAULT_POLICY_FILE = Path(__file__).with_name("policies.json")  # package data; shared by api-gateway and user-service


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
        """Every len(keys) calls, drop expired stamps of every key and delete empty keys (amortised O(1))."""
        self._ops += 1
        if self._ops < max(len(self._logs), 64):
            return
        self._ops = 0
        for key in list(self._logs):
            stamps, longest = self._logs[key]
            del stamps[: bisect_right(stamps, now_ms - longest)]
            if not stamps:
                del self._logs[key]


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


class CounterStoreUnavailable(Exception):
    """The counting service did not answer; a caller that asked for `fail_open=False` decides what to do."""


class LocalCacheCounterStore:
    """Counts in the `local-cache` service. Any failure logs an ERROR at most every 10 s, then allows the request
    (fail open, the default) or raises `CounterStoreUnavailable` (`fail_open=False`).
    Circuit breaker (P3-10): after a failure no request is sent for `retry_after_seconds`; then one request tries,
    and a success closes the breaker. `clock` returns seconds."""

    LOG_EVERY_S = 10.0

    def __init__(self, base_url: str, client: httpx.AsyncClient | None = None, fail_open: bool = True,
                 retry_after_seconds: float = 5.0, clock: Callable[[], float] = time.monotonic) -> None:
        self._fail_open = fail_open
        self._url = base_url.rstrip("/") + "/v1/record"
        self._client = client or httpx.AsyncClient(timeout=1.0)
        self._retry_after = retry_after_seconds
        self._clock = clock
        self._open_until: float | None = None  # None: closed, every call asks local-cache
        self._last_logged = -self.LOG_EVERY_S

    async def record_and_allow(self, key: str, rules: Sequence[Rule]) -> Decision:
        if self._open_until is not None:
            now = self._clock()
            if now < self._open_until:
                return self._unavailable(RuntimeError("circuit open after a recent failure"))
            self._open_until = now + self._retry_after  # this call is the one try; concurrent calls keep skipping
        body = {"key": key, "rules": [{"limit": r.limit, "window_ms": r.window_ms} for r in rules]}
        try:
            r = await self._client.post(self._url, json=body, timeout=1.0)
            if r.status_code != 200:
                raise RuntimeError(f"local-cache answered {r.status_code}")
            data = r.json()
            decision = Decision(bool(data["allowed"]), int(data["retry_after_ms"]))
        except Exception as e:  # connect error, timeout, bad status, bad body
            self._open_until = self._clock() + self._retry_after
            return self._unavailable(e)
        self._open_until = None
        return decision

    def _unavailable(self, e: Exception) -> Decision:
        now = self._clock()
        if now - self._last_logged >= self.LOG_EVERY_S:
            self._last_logged = now
            log.error("local-cache unavailable, %s: %s", "allowing the request" if self._fail_open else "counting in process",
                      e or type(e).__name__)
        if not self._fail_open:
            raise CounterStoreUnavailable(str(e)) from e
        return Decision(True, 0)


class FallbackCounterStore:
    """Asks `primary` first; when it raises `CounterStoreUnavailable`, counts in `fallback` instead. Back on `primary` once it answers."""

    def __init__(self, primary: RateLimitCounterStore, fallback: RateLimitCounterStore) -> None:
        self._primary = primary
        self._fallback = fallback

    async def record_and_allow(self, key: str, rules: Sequence[Rule]) -> Decision:
        try:
            return await self._primary.record_and_allow(key, rules)
        except CounterStoreUnavailable:
            return await self._fallback.record_and_allow(key, rules)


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
