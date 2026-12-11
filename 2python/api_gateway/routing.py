"""Step 1 of a request: is this method and path served at all (Design Doc 4.9)."""

from enum import Enum
from typing import Protocol


class Route(Enum):
    PROXY = "proxy"  # forward to an upstream
    HEALTHZ = "healthz"  # answered by api-gateway itself


class RouteMatcher(Protocol):
    def match(self, method: str, path: str) -> Route | None:
        """None means 404."""


class NaivePrefixRouter:
    """local: an explicit route table."""

    _TABLE = {("POST", "/graphql"): Route.PROXY, ("GET", "/healthz"): Route.HEALTHZ}

    def match(self, method: str, path: str) -> Route | None:
        return self._TABLE.get((method, path))


class AwsPassthroughRouter:
    """dev: no table; the ALB listener rules decide which paths reach us."""

    def match(self, method: str, path: str) -> Route | None:
        return Route.PROXY
