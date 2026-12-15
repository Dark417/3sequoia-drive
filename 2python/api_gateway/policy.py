"""Where rate-limit policies come from (Design Doc 4.9): read from memory per request, fed by an adapter.

An adapter reaches the store only through `watch(callback)`: it calls `callback(policies)` with the whole set,
first at once and then whenever its source changes.
"""

import logging
import os
import threading
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import Protocol

from sequoia_common.ratelimit import DEFAULT_POLICY_FILE, Policy, load_policy_file

log = logging.getLogger(__name__)

POLL_INTERVAL_S = 2.0

PolicyCallback = Callable[[Mapping[str, Policy]], None]


class PolicyProvider(Protocol):
    def get(self, name: str) -> Policy:
        """The named policy; KeyError if there is none."""


class InMemoryPolicyStore:
    """The policies in use. `replace` swaps the whole dict in one assignment, so reads need no lock."""

    def __init__(self, policies: Mapping[str, Policy] | None = None) -> None:
        self._policies: dict[str, Policy] = dict(policies or {})

    def replace(self, policies: Mapping[str, Policy]) -> None:
        self._policies = dict(policies)

    def get(self, name: str) -> Policy:
        return self._policies[name]


class FilePolicyAdapter:
    """local: a JSON policy file, checked every 2 s; a changed file replaces the whole set, a bad one is ignored."""

    def __init__(self, path: str | Path, required: Collection[str] = (), interval_s: float = POLL_INTERVAL_S) -> None:
        self._path = Path(path)
        self._required = tuple(required)  # a file without these names is bad: the caller looks them up per request
        self._interval_s = interval_s
        self._stop = threading.Event()
        self._seen: tuple[int, int] | None = None  # None: the file was missing at the last look
        self._unread: tuple[int, int] | None = None  # the version whose read failed last; logged once
        self._callback: PolicyCallback | None = None

    def watch(self, callback: PolicyCallback) -> None:
        """Load now (a bad file here refuses to start), then poll in a daemon thread until `close()`."""
        self._seen = self._signature()
        callback(self._load())
        self._callback = callback
        threading.Thread(target=self._run, name="policy-file", daemon=True).start()

    def check_once(self) -> None:
        """Reload if the file's mtime or size changed since the last look (a missing file is logged once)."""
        try:
            sig = self._signature()
        except OSError:
            sig = None
        if sig == self._seen:
            return
        try:
            policies = self._load()
        except ValueError as e:  # this version is bad for good: remember it, so it is logged once
            self._seen = sig
            log.error("policy file %s not loaded, keeping the current policies: %s", self._path, e)
            return
        except OSError as e:  # missing, or not readable right now (file lock, permissions)
            if sig is None or sig != self._unread:
                log.error("policy file %s not loaded, keeping the current policies: %s", self._path, e)
            self._unread = sig
            if sig is None:
                self._seen = None
            return  # a file that exists stays unseen: the next poll reads it again
        self._seen = sig
        assert self._callback is not None
        self._callback(policies)
        log.info("policy file %s reloaded: %s", self._path, ", ".join(sorted(policies)))

    def close(self) -> None:
        self._stop.set()

    def _load(self) -> dict[str, Policy]:
        policies = load_policy_file(self._path)
        missing = [name for name in self._required if name not in policies]
        if missing:
            raise ValueError(f"missing policies: {', '.join(missing)}")
        return policies

    def _signature(self) -> tuple[int, int]:
        st = os.stat(self._path)
        return st.st_mtime_ns, st.st_size

    def _run(self) -> None:
        while not self._stop.wait(self._interval_s):
            self.check_once()


class EtcdPolicyAdapter:
    """dev: policies under an etcd prefix. Port only; wired in P8."""

    def __init__(self, host: str, port: int) -> None:
        self.host, self.port = host, port

    def watch(self, callback: PolicyCallback) -> None:
        raise NotImplementedError("P8")


class ZookeeperPolicyAdapter:
    """dev: policies under a ZooKeeper znode. Port only; wired in P8."""

    def __init__(self, host: str, port: int) -> None:
        self.host, self.port = host, port

    def watch(self, callback: PolicyCallback) -> None:
        raise NotImplementedError("P8")
