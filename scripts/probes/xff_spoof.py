"""Forged X-Forwarded-For check (review PR #2, finding 2): `verify.py phase P3` calls run() after failover.

Steps: (1) start a second api-gateway of the selected STACK on a free port with dev.py's start command
(`dev.api_gateway_cmd`, or the Java jar),
the same local-cache and upstreams, and a temporary policy file where `anonymous` is 5 per 60 s;
(2) anonymous `{ __typename }` until it is limited: the 6th request is 429 at the latest;
(3) 20 requests each with a different X-Forwarded-For, and one with `Forwarded: for=...`: all must be 429;
(4) stop that api-gateway and delete the file.
The anonymous key `ip:<peer>` is shared with the stack's api-gateway through local-cache, and the acceptance tests
and the failover check have just sent anonymous requests from this address, so step 2 accepts a 429 before the 6th.
The check_* functions are pure (answers in, messages out) so unit tests can feed them bad data.
"""
import json
import os
import pathlib
import secrets
import socket
import sys
import tempfile

import httpx

REPO = pathlib.Path(__file__).resolve().parents[2]
PORT_BASE = {"python": 9080, "java": 8080}
LIMIT = 5
PING = {"query": "{ __typename }"}


def check_limited(statuses: list[int]) -> list[str]:
    """Step 2: LIMIT + 1 plain requests are 200 until the first 429, and the last one is 429."""
    first_429 = statuses.index(429) if 429 in statuses else len(statuses)
    if any(s != 200 for s in statuses[:first_429]) or any(s != 429 for s in statuses[first_429:]) or first_429 > LIMIT:
        return [f"step 2 (anonymous limit {LIMIT} per 60 s): expected 200s then 429 by request {LIMIT + 1}, "
                f"got {statuses}"]
    return []


def check_spoofed(answers: list[tuple[str, int]]) -> list[str]:
    """Step 3: every request with a forged client-address header is still refused (header, status)."""
    passed = [(h, s) for h, s in answers if s != 429]
    if not passed:
        return []
    return [f"step 3 (forged client address): {len(passed)} of {len(answers)} requests were not 429 although the "
            f"anonymous limit was used up, e.g. {passed[:3]}; the header changed the rate-limit key"]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


def run(stack=None) -> list[str]:
    """Run the four steps against a running stack; returns the problems (empty = OK)."""
    sys.path.insert(0, str(REPO / "scripts"))
    import dev

    stack_name = os.environ.get("STACK", "python")
    base = PORT_BASE[stack_name]
    policies = json.loads((REPO / "2python" / "sequoia_common" / "policies.json").read_text(encoding="utf-8"))
    policies["anonymous"].update(sustained_limit=LIMIT, window_seconds=60)
    fd, policy_name = tempfile.mkstemp(prefix="xff-policy-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(policies, f)
    port = _free_port()
    if stack_name == "java":  # the edge under test is the selected stack's (review PR #2 round 2): the jar dev.py built
        cmd, cwd, extra = ["java", "-jar", "api-gateway/build/libs/api-gateway.jar"], REPO / "1java", {"SERVER_PORT": str(port)}
    else:
        cmd, cwd, extra = dev.api_gateway_cmd(port), REPO / "2python", {}
    probe = dev.Stack([{
        "name": "api-gateway-xff-probe",
        "url": f"http://localhost:{port}/healthz",
        "cmd": cmd,
        "cwd": cwd,
        "env": {**extra, "GATEWAY_UPSTREAMS": f"http://localhost:{base + 1},http://localhost:{base + 5}",
                "LOCAL_CACHE_URL": f"http://localhost:{base + 9}", "GATEWAY_RL_POLICY_FILE": policy_name,
                "JWT_SECRET": secrets.token_hex(32)},  # only anonymous requests are sent
    }])
    try:
        probe.start("api-gateway-xff-probe")
        with httpx.Client(timeout=15) as client:
            def ping(headers: dict[str, str] | None = None) -> int:
                return client.post(f"http://localhost:{port}/graphql", json=PING, headers=headers).status_code

            statuses = [ping() for _ in range(LIMIT + 1)]
            print(f"forged X-Forwarded-For: plain anonymous requests {statuses}", flush=True)
            forged = [f"X-Forwarded-For: 203.0.113.{i}" for i in range(1, 21)] + ["Forwarded: for=198.51.100.7"]
            answers = [(h, ping(dict([h.split(": ", 1)]))) for h in forged]
            print(f"forged X-Forwarded-For: statuses with forged headers {sorted({s for _, s in answers})}", flush=True)
        return check_limited(statuses) + check_spoofed(answers)
    except SystemExit:
        return ["step 1: the extra api-gateway did not start (its output is above)"]
    finally:
        probe.stop_all()
        os.unlink(policy_name)
