"""Build every image of one group, start each container, and check it (P8-F2): `python scripts/image_check.py python`
(or `java`, `gateway`).

Checks per image: `/healthz` answers 200, the process is not root, the image holds no `.data/` and no JWT_SECRET.
Needs a Docker daemon (GitHub Actions, or the PC); nothing is pushed. Exit 0 = every image passed.
"""
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# group -> [(image, Dockerfile, build args, environment of the check)]. The databases of the check are SQLite files in
# /tmp of the container: this checks the image, not the database (that is P8-F2-T4).
PYTHON = [
    ("api-gateway", "api_gateway", {"GATEWAY_UPSTREAMS": "http://localhost:9", "GATEWAY_RL_STORE": "in_process"}),
    ("user-service", "user_service", {"USER_DB_URL": "sqlite+aiosqlite:////tmp/user.db"}),
    ("fleet-service", "fleet_service", {"FLEET_DB_URL": "sqlite+aiosqlite:////tmp/fleet.db"}),
    ("booking-service", "booking_service", {"BOOKING_DB_URL": "sqlite+aiosqlite:////tmp/booking.db"}),
    ("payment-service", "payment_service", {"PAYMENT_DB_URL": "sqlite+aiosqlite:////tmp/payment.db"}),
]
JAVA = [  # the same settings as 2python; the database URLs are JDBC URLs
    ("api-gateway", PYTHON[0][2]),
    ("user-service", {"USER_DB_URL": "jdbc:sqlite:/tmp/user.db"}),
    ("fleet-service", {"FLEET_DB_URL": "jdbc:sqlite:/tmp/fleet.db"}),
    ("booking-service", {"BOOKING_DB_URL": "jdbc:sqlite:/tmp/booking.db"}),
    ("payment-service", {"PAYMENT_DB_URL": "jdbc:sqlite:/tmp/payment.db"}),
]
GROUPS = {
    "python": [(f"sequoia-python-{name}", "2python/Dockerfile", {"SERVICE": package}, env) for name, package, env in PYTHON],
    "java": [(f"sequoia-java-{name}", "1java/Dockerfile", {"SERVICE": name}, env) for name, env in JAVA],
    "gateway": [("sequoia-graphql-gateway", "graphql-gateway/Dockerfile", {}, {})],  # shared by both stacks
}
PORT = 8080  # inside the container; the host port is picked by Docker


def docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], cwd=REPO, capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"docker {' '.join(args[:2])} failed:\n{done.stdout[-3000:]}\n{done.stderr[-3000:]}")
    return done.stdout.strip()


def wait_for_healthz(url: str, seconds: int = 90) -> None:
    deadline, last = time.monotonic() + seconds, None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as reply:
                if reply.status == 200:
                    return
                last = reply.status
        except OSError as exc:
            last = exc
        time.sleep(1)
    raise RuntimeError(f"{url} did not answer 200 within {seconds} s (last: {last})")


def build(image: str, dockerfile: str, build_args: dict) -> None:
    args = [a for k, v in build_args.items() for a in ("--build-arg", f"{k}={v}")]
    docker("build", "-f", dockerfile, *args, "-t", image, ".")


def boot_jars() -> None:
    """1java/Dockerfile copies the boot jars (as scripts/dev.py builds them)."""
    wrapper = REPO / "1java" / ("gradlew.bat" if os.name == "nt" else "gradlew")
    if subprocess.run([str(wrapper), "bootJar", "-q"], cwd=REPO / "1java").returncode != 0:
        raise RuntimeError("gradlew bootJar failed")


def check(image: str, dockerfile: str, build_args: dict, env: dict) -> None:
    build(image, dockerfile, build_args)
    config = json.loads(docker("image", "inspect", "--format", "{{json .Config}}", image))
    if any(e.startswith("JWT_SECRET=") for e in config.get("Env") or []):
        raise RuntimeError("the image holds a JWT_SECRET")
    # The secret exists only for this check and only in the container's environment.
    env = {"JWT_SECRET": secrets.token_hex(32), **env}
    envs = [a for k, v in env.items() for a in ("-e", f"{k}={v}")]
    container = docker("run", "-d", "-p", f"127.0.0.1::{PORT}", *envs, image)
    try:
        host_port = docker("port", container, str(PORT)).splitlines()[0].rsplit(":", 1)[1]
        try:
            wait_for_healthz(f"http://127.0.0.1:{host_port}/healthz")
        except RuntimeError:
            logs = subprocess.run(["docker", "logs", "--tail", "60", container], capture_output=True, text=True)
            print(logs.stdout + logs.stderr, flush=True)
            raise
        uid = docker("exec", container, "id", "-u")
        if uid == "0":
            raise RuntimeError("the container runs as root")
        found = docker("exec", container, "sh", "-c", "find / -xdev -type d -name .data -not -path '/proc/*' 2>/dev/null | head -5")
        if found:
            raise RuntimeError(f"the image holds a .data folder: {found}")
        print(f"ok  {image}: /healthz 200, uid {uid}, no .data, no secret", flush=True)
    finally:
        subprocess.run(["docker", "rm", "-f", container], capture_output=True)


def main() -> int:
    group = sys.argv[1] if len(sys.argv) == 2 else ""
    if group not in GROUPS:
        print(f"usage: python scripts/image_check.py <{' | '.join(GROUPS)}>")
        return 2
    if group == "java":
        try:
            boot_jars()
        except RuntimeError as exc:
            print(exc)
            return 1
    failed = []
    for image, dockerfile, build_args, env in GROUPS[group]:
        try:
            check(image, dockerfile, build_args, env)
        except RuntimeError as exc:
            failed.append(image)
            print(f"RED {image}: {exc}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
