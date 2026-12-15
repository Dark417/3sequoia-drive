"""Regression for P3 eval E1: one customer on 300 connections must not beat the limit or hurt anyone else.

Black box, HTTP only, through api-gateway. Fresh accounts, so the counters start at zero.
"""
import asyncio
import collections
import os
import threading
import uuid

import httpx

HTTP_BASE = {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
EDGE = f"http://localhost:{HTTP_BASE}"
GATEWAY = f"http://localhost:{HTTP_BASE + 1}"  # registering here keeps the edge's anonymous bucket out of it
CONNECTIONS, REQUESTS = 300, 3000
SUSTAINED_LIMIT, BURST_LIMIT = 600, 100  # the `user` policy: 600 per 60 s, 100 per second


def register() -> str:
    m = "mutation($e: String!) { register(email: $e, password: \"e2e password\") { token } }"
    e = f"many-conn-{uuid.uuid4().hex[:12]}@example.com"
    return httpx.post(f"{GATEWAY}/graphql", json={"query": m, "variables": {"e": e}}, timeout=15).json()["data"]["register"]["token"]


def bystander(quiet: str, answers: collections.Counter, done: threading.Event) -> None:
    """Own thread and a new connection per request, so the crowd in the test's own event loop cannot delay it
    into the server's 5 s keep-alive close."""
    while not done.wait(0.2):
        try:
            r = httpx.post(f"{EDGE}/graphql", json={"query": "{ me { id } }"}, headers={"Authorization": f"Bearer {quiet}"}, timeout=30)
            answers[r.status_code] += 1
        except httpx.HTTPError as e:
            answers[type(e).__name__] += 1


async def crowd(noisy: str) -> collections.Counter:
    answers = collections.Counter()
    todo = iter(range(REQUESTS))
    # The server closes a connection idle for 5 s; this busy loop can take seconds to reuse one, and a request sent
    # into that close is a ReadError of the test, not of the edge. Dropping idle connections after 1 s avoids the race.
    limits = httpx.Limits(max_connections=CONNECTIONS, max_keepalive_connections=CONNECTIONS, keepalive_expiry=1.0)

    async def worker(client: httpx.AsyncClient) -> None:
        for _ in todo:
            try:
                r = await client.post(f"{EDGE}/graphql", json={"query": "{ __typename }"}, headers={"Authorization": f"Bearer {noisy}"})
                answers[r.status_code] += 1
            except httpx.HTTPError as e:
                answers[type(e).__name__] += 1

    async with httpx.AsyncClient(timeout=30, limits=limits) as client:
        await asyncio.gather(*(worker(client) for _ in range(CONNECTIONS)))
    return answers


def test_one_customer_on_300_connections_stays_limited_and_others_are_served():
    noisy, quiet = register(), register()
    quiet_answers, done = collections.Counter(), threading.Event()
    watcher = threading.Thread(target=bystander, args=(quiet, quiet_answers, done))
    watcher.start()
    try:
        noisy_answers = asyncio.run(crowd(noisy))
    finally:
        done.set()
        watcher.join()
    ok = noisy_answers[200]
    assert ok + noisy_answers[429] == REQUESTS, f"only 200 and 429 expected: {dict(noisy_answers)}"
    assert BURST_LIMIT <= ok <= SUSTAINED_LIMIT, dict(noisy_answers)
    assert set(quiet_answers) == {200}, f"the bystander must always be served: {dict(quiet_answers)}"
