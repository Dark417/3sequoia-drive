"""Rate limit probe (P3-6): a fresh account sends a burst through the edge; checks the `user` policy.

    python scripts/probes/rate_limit.py        (STACK=python|java, default python)

Counts 200 and 429, checks Retry-After (1 to 60 s) and the RATE_LIMITED code, measures how long until the
account is served again, and checks that another account's `me` returns that account while the first is limited,
sent during the burst (review PR #2 round 2). The expected id comes from the register answer, "during the burst" is
judged when the request is sent, and its latency is checked on its own (review PR #2 round 3).
Prints every problem and exits 1; prints OK and exits 0 when the policy is met.
"""
import os
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx

EDGE = "http://localhost:%d" % {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
BURST = 400  # more than the burst limit (100 per second) and below the sustained limit (600 per 60 s) plus margin
BURST_LIMIT = 100
PING = "{ __typename }"
ME = "{ me { id } }"
BYSTANDER_MAX_S = 5.0  # the other account's answer may wait behind the burst, but not this long


def register() -> tuple[str, str]:
    """A fresh account: (token, user id), both from the register answer."""
    m = "mutation($e: String!) { register(email: $e, password: \"probe password\") { token user { id } } }"
    r = httpx.post(f"{EDGE}/graphql", json={"query": m, "variables": {"e": f"rl-{uuid.uuid4().hex[:12]}@example.com"}}, timeout=30)
    data = r.json()["data"]["register"]
    return data["token"], data["user"]["id"]


def post(token: str, query: str = PING) -> httpx.Response:
    return httpx.post(f"{EDGE}/graphql", json={"query": query}, headers={"Authorization": f"Bearer {token}"}, timeout=30)


def check_burst(answers: list[tuple[int, str | None, str | None]]) -> list[str]:
    """Answers are (status, Retry-After header, error code). The first 100 within a second must pass; the rest must be refused cleanly."""
    ok = sum(s == 200 for s, _, _ in answers)
    limited = [a for a in answers if a[0] == 429]
    problems = []
    if ok + len(limited) != len(answers):
        problems.append(f"statuses other than 200 and 429: {sorted({s for s, _, _ in answers} - {200, 429})}")
    if ok < BURST_LIMIT:
        problems.append(f"only {ok} requests passed; the burst limit promises at least {BURST_LIMIT}")
    if not limited:
        problems.append(f"{len(answers)} requests in a moment never got a 429")
    for _, retry, code in limited:
        if code != "RATE_LIMITED":
            problems.append(f"a 429 carried code {code!r}, expected RATE_LIMITED")
            break
    for _, retry, _ in limited:
        if retry is None or not retry.isdigit() or not 1 <= int(retry) <= 60:
            problems.append(f"a 429 carried Retry-After {retry!r}, expected whole seconds from 1 to 60")
            break
    return problems


def check_bystander(status: int, body: dict | None, expected_id: str, during_burst: bool, seconds: float = 0.0) -> list[str]:
    """The other account's `me`, sent while the first account was limited and the burst was still running."""
    if not during_burst:
        return ["the other account's request was not sent while the burst was running and the first account limited"]
    if seconds > BYSTANDER_MAX_S:
        return [f"another account waited {seconds:.1f} s for its answer during the burst (at most {BYSTANDER_MAX_S} s)"]
    if status != 200:
        return [f"another account got {status} while the first was limited"]
    got = ((body or {}).get("data") or {}).get("me") or {}
    if got.get("id") != expected_id:
        return [f"another account's me returned {got.get('id')!r}, expected {expected_id!r}"]
    return []


def main() -> int:
    noisy, _ = register()
    quiet, quiet_id = register()
    limited, done, count_lock = threading.Event(), [0], threading.Lock()

    def one(_: int) -> tuple[int, str | None, str | None]:
        r = post(noisy)
        with count_lock:
            done[0] += 1
        code = ((r.json().get("errors") or [{}])[0].get("extensions") or {}).get("code") if r.status_code == 429 else None
        if r.status_code == 429:
            limited.set()
        return r.status_code, r.headers.get("retry-after"), code

    bystander: dict = {}

    def watch() -> None:  # the other account asks while the first one is limited and the burst is still going
        bystander["during"] = limited.wait(30) and done[0] < BURST  # judged when it is sent
        sent = time.monotonic()
        r = post(quiet, ME)
        bystander["seconds"] = time.monotonic() - sent
        bystander["status"], bystander["body"] = r.status_code, r.json() if r.status_code == 200 else None

    started = time.monotonic()
    watcher = threading.Thread(target=watch)
    watcher.start()
    with ThreadPoolExecutor(60) as pool:
        answers = list(pool.map(one, range(BURST)))
    took = time.monotonic() - started  # before the bystander: it waits up to 30 s when no 429 came
    watcher.join()
    ok = sum(s == 200 for s, _, _ in answers)
    print(f"burst of {BURST} in {took:.2f} s: {ok} x 200, {BURST - ok} x 429")
    retries = [int(r) for s, r, _ in answers if s == 429 and r and r.isdigit()]
    print(f"Retry-After: min {min(retries, default=None)}, max {max(retries, default=None)}")
    problems = check_burst(answers)

    other = check_bystander(bystander["status"], bystander["body"], quiet_id, bystander["during"], bystander["seconds"])
    problems += other
    if not other:
        print(f"another account was served as itself while the first was limited, during the burst ({bystander['seconds']:.2f} s)")

    t0 = time.monotonic()
    status = 429
    while status == 429 and time.monotonic() - t0 < 65:
        time.sleep(0.25)
        status = post(noisy).status_code
    print(f"recovery: first 200 again after {time.monotonic() - t0:.1f} s (status {status})")
    if status != 200:
        problems.append("the limited account was not served again within 65 s")

    for p in problems:
        print(f"PROBLEM: {p}")
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
