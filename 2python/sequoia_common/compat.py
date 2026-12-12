"""Import-time workarounds shared by the services."""

import importlib.util
import sys


def remember_missing_sniffio() -> None:
    """httpcore tries `import sniffio` on every pool lock; when it is not installed, each failed import rescans
    sys.path on disk (about 12 times a request, half a service's CPU under load). Remember the miss once.
    Call it before the first `import httpx`. Does nothing when sniffio is installed."""
    if importlib.util.find_spec("sniffio") is None:
        sys.modules["sniffio"] = None  # type: ignore[assignment]
