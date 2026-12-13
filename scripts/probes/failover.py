"""Upstream failover check (P3-6; Roadmap P3 exit criterion): `verify.py phase P3` calls run() with the stack handle.

Steps: (1) stop replica B; (2) 50 `{ __typename }` through the edge: all 200, all served by replica A;
(3) start replica B again; within 10 s requests are served by both replicas again.
The check_* functions are pure (answers in, messages out) so unit tests can feed them bad data.
Answers are (status code, X-Upstream value or None).
"""
import os
import time

import httpx

PORT_BASE = {"python": 9080, "java": 8080}
REQUESTS = 50
RECOVERY_SECONDS = 10
PING = {"query": "{ __typename }"}
REPLICA_B = "graphql-gateway-b"


def check_survivor(answers: list[tuple[int, str | None]], survivor: str) -> list[str]:
    """Step 2: every answer is 200 and was served by `survivor`."""
    problems = []
    bad = sorted({status for status, _ in answers if status != 200})
    if bad:
        problems.append(f"step 2 (replica B stopped): {sum(s != 200 for s, _ in answers)} of {len(answers)} requests "
                        f"were not 200 (statuses {bad})")
    others = sorted({str(up) for status, up in answers if status == 200 and up != survivor})
    if others:
        problems.append(f"step 2 (replica B stopped): requests were served by {others}, expected only {survivor}")
    return problems


def check_recovered(seen: set[str | None], replicas: list[str]) -> list[str]:
    """Step 3: after replica B is back, every replica has served a request."""
    missing = [r for r in replicas if r not in seen]
    return [f"step 3 (replica B started again): after {RECOVERY_SECONDS} s {missing} never served a request "
            f"(seen: {sorted(str(s) for s in seen)})"] if missing else []


def check_owned(stack) -> list[str]:
    """The check stops and starts replica B, so this run must have started it (not reused, SEQUOIA_REUSE=1)."""
    if stack.owns(REPLICA_B):
        return []
    return [f"{REPLICA_B} was already running and is reused (SEQUOIA_REUSE=1); the failover check stops and starts it, "
            "so it needs a stack of its own. Stop the running stack, or run without SEQUOIA_REUSE."]


def served_in_time(status: int, upstream: str | None, late: bool) -> str | None:
    """Step 3 counts a replica only for an HTTP 200 that arrived before the deadline (a 5xx names its upstream too)."""
    return upstream if status == 200 and not late else None


def run(stack, edge: str | None = None) -> list[str]:
    """Run the three steps against a running stack; returns the problems (empty = OK)."""
    problems = check_owned(stack)
    if problems:
        return problems
    base = PORT_BASE[os.environ.get("STACK", "python")]
    edge = edge or f"http://localhost:{base}"
    replica_a, replica_b = f"http://localhost:{base + 1}", f"http://localhost:{base + 5}"
    with httpx.Client(timeout=15) as client:
        def ping(timeout: float = 15) -> tuple[int, str | None]:
            r = client.post(f"{edge}/graphql", json=PING, timeout=timeout)
            return r.status_code, r.headers.get("x-upstream")

        print("upstream failover: stopping graphql-gateway-b", flush=True)
        stack.stop(REPLICA_B)
        answers = [ping() for _ in range(REQUESTS)]
        problems = check_survivor(answers, replica_a)
        print(f"upstream failover: {len(answers)} requests with B down, statuses {sorted({s for s, _ in answers})}, "
              f"served by {sorted({str(u) for _, u in answers})}", flush=True)
        print("upstream failover: starting graphql-gateway-b", flush=True)
        stack.start(REPLICA_B)
        seen: set[str | None] = set()
        deadline = time.monotonic() + RECOVERY_SECONDS
        while (left := deadline - time.monotonic()) > 0 and not {replica_a, replica_b} <= seen:
            try:
                status, upstream = ping(timeout=left)  # an answer after the deadline does not count
            except httpx.TimeoutException:
                break
            seen.add(served_in_time(status, upstream, late=time.monotonic() > deadline))
            time.sleep(0.05)
        seen.discard(None)
        print(f"upstream failover: after restart served by {sorted(str(u) for u in seen)}", flush=True)
        return problems + check_recovered(seen, [replica_a, replica_b])
