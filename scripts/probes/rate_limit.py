"""Rate limit probe (P3-6): a fresh account sends a burst through the edge; checks the `user` policy.

    python scripts/probes/rate_limit.py        (STACK=python|java, default python)

Counts 200 and 429, checks Retry-After (1 to 60 s) and the RATE_LIMITED code, measures how long until the
account is served again, and checks that another account is served while the first is limited.
Prints every problem and exits 1; prints OK and exits 0 when the policy is met.
"""
import os
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx

EDGE = "http://localhost:%d" % {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
BURST = 400  # more than the burst limit (100 per second) and below the sustained limit (600 per 60 s) plus margin
BURST_LIMIT = 100
PING = "{ __typename }"
ME = "{ me { id } }"


def register() -> str:
    m = "mutation($e: String!) { register(email: $e, password: \"probe password\") { token } }"
    r = httpx.post(f"{EDGE}/graphql", json={"query": m, "variables": {"e": f"rl-{uuid.uuid4().hex[:12]}@example.com"}}, timeout=30)
    return r.json()["data"]["register"]["token"]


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


def main() -> int:
    noisy, quiet = register(), register()

    def one(_: int) -> tuple[int, str | None, str | None]:
        r = post(noisy)
        code = ((r.json().get("errors") or [{}])[0].get("extensions") or {}).get("code") if r.status_code == 429 else None
        return r.status_code, r.headers.get("retry-after"), code

    started = time.time()
    with ThreadPoolExecutor(60) as pool:
        answers = list(pool.map(one, range(BURST)))
    ok = sum(s == 200 for s, _, _ in answers)
    print(f"burst of {BURST} in {time.time() - started:.2f} s: {ok} x 200, {BURST - ok} x 429")
    retries = [int(r) for s, r, _ in answers if s == 429 and r and r.isdigit()]
    print(f"Retry-After: min {min(retries, default=None)}, max {max(retries, default=None)}")
    problems = check_burst(answers)

    other = post(quiet, ME)
    if other.status_code != 200:
        problems.append(f"another account got {other.status_code} while the first was limited")
    else:
        print("another account was served while the first was limited")

    t0 = time.time()
    status = 429
    while status == 429 and time.time() - t0 < 65:
        time.sleep(0.25)
        status = post(noisy).status_code
    print(f"recovery: first 200 again after {time.time() - t0:.1f} s (status {status})")
    if status != 200:
        problems.append("the limited account was not served again within 65 s")

    for p in problems:
        print(f"PROBLEM: {p}")
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
