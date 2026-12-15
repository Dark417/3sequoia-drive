"""Step 5 of a request: which upstream replica answers it (Design Doc 4.9)."""

import asyncio
import contextlib
from typing import Protocol

import httpx

HEALTH_INTERVAL_S = 2.0
HEALTH_TIMEOUT_S = 1.0


class UpstreamBalancer(Protocol):
    def pick(self, exclude: str | None = None) -> str | None:
        """The base URL to use next (never `exclude`), or None when no upstream is usable."""

    def mark_down(self, upstream: str) -> None:
        """A connection to `upstream` could not be made."""

    async def start(self) -> None: ...

    async def stop(self) -> None: ...


class NaiveRoundRobinBalancer:
    """local: strict rotation over the healthy replicas; GET /healthz on each every 2 s."""

    def __init__(self, upstreams: list[str], client: httpx.AsyncClient):
        if not upstreams:
            raise ValueError("naive_round_robin needs GATEWAY_UPSTREAMS")
        self._upstreams = list(upstreams)
        self._healthy = set(upstreams)
        self._next = 0
        self._client = client
        self._task: asyncio.Task | None = None

    def pick(self, exclude: str | None = None) -> str | None:
        n = len(self._upstreams)
        for i in range(n):
            idx = (self._next + i) % n
            upstream = self._upstreams[idx]
            if upstream in self._healthy and upstream != exclude:
                self._next = idx + 1
                return upstream
        return None

    def mark_down(self, upstream: str) -> None:
        self._healthy.discard(upstream)

    async def check_once(self) -> None:
        """One active check of every replica: one failure marks it down, one success brings it back.
        It does not move the rotation."""
        results = await asyncio.gather(*(self._probe(u) for u in self._upstreams))
        for upstream, ok in zip(self._upstreams, results):
            if ok:
                self._healthy.add(upstream)
            else:
                self._healthy.discard(upstream)

    async def _probe(self, upstream: str) -> bool:
        try:
            r = await self._client.get(f"{upstream}/healthz", timeout=HEALTH_TIMEOUT_S)
        except httpx.HTTPError:
            return False
        return r.status_code == 200

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(HEALTH_INTERVAL_S)
            await self.check_once()

    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task


class AwsAlbPassthroughBalancer:
    """dev: one address (the ALB or the ECS service name); the ALB does the health checks."""

    def __init__(self, url: str | None):
        if not url:
            raise ValueError("aws_alb_passthrough needs GATEWAY_UPSTREAM_URL")
        self._url = url

    def pick(self, exclude: str | None = None) -> str | None:
        return None if exclude == self._url else self._url

    def mark_down(self, upstream: str) -> None:
        pass

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass
