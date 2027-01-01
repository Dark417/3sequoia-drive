"""Start one stack from its images on Postgres and Redis and run the smoke test against it (P8-F2-T4):
`python scripts/image_stack.py <python|java>`.

Needs a Docker daemon with `docker compose` (GitHub Actions, or the PC) and JDK 21 (Flyway; `java` also builds the boot
jars). Nothing is pushed. Exit 0 = every container answered `/healthz` and `tests/e2e/test_smoke.py` passed.
"""
import os
import secrets
import subprocess
import sys
import time

import databases
import image_check
import migrate

REPO = image_check.REPO
COMPOSE = ["docker", "compose", "-p", "sequoia-images", "-f", "infra/local/compose.yaml", "-f", "infra/local/images.compose.yaml"]
HTTP_PREFIX = {"python": "908", "java": "808"}  # the ports of scripts/dev.py: prefix + 0..9
LOCAL_CACHE = {"python": ("2python/Dockerfile", "local_cache"), "java": ("1java/Dockerfile", "local-cache")}
IN_NETWORK_PG_URL = "postgresql://sequoia:sequoia@postgres:5432/postgres"  # the role of infra/local/compose.yaml
PORTS = "01234569"  # api-gateway, graphql-gateway, user, fleet, booking, graphql-gateway-b, payment, local-cache


def container_env(stack: str) -> dict[str, str]:
    """What images.compose.yaml reads. The databases are the ones `databases.postgres(stack, run="images")` makes,
    under the name the containers know the server by."""
    env = {"STACK": stack, "HTTP_PREFIX": HTTP_PREFIX[stack], "JWT_SECRET": secrets.token_hex(32)}
    for service in migrate.SERVICES:
        name = databases.database_name("images", service)
        env[f"{service.upper()}_DB_URL"] = databases.service_url(stack, IN_NETWORK_PG_URL, name)
    return env


def build(stack: str) -> None:
    if stack == "java":
        image_check.boot_jars()
    dockerfile, service = LOCAL_CACHE[stack]
    images = image_check.GROUPS[stack] + image_check.GROUPS["gateway"] + [
        (f"sequoia-{stack}-local-cache", dockerfile, {"SERVICE": service}, {})]
    for image, dockerfile, build_args, _ in images:
        print(f"== build {image}", flush=True)
        image_check.build(image, dockerfile, build_args)


def wait_for_postgres(seconds: int = 60) -> None:
    deadline = time.monotonic() + seconds
    while True:
        try:
            databases.admin(os.environ.get("PG_URL") or databases.DEFAULT_PG_URL, "SELECT 1")
            return
        except Exception:  # noqa: BLE001  the server is still starting: any connection error
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


def main() -> int:
    stack = sys.argv[1] if len(sys.argv) == 2 else ""
    if stack not in HTTP_PREFIX:
        print("usage: python scripts/image_stack.py <python | java>")
        return 2
    build(stack)
    env = os.environ | container_env(stack)
    try:
        subprocess.run([*COMPOSE, "up", "-d", "postgres", "redis"], cwd=REPO, env=env, check=True)
        wait_for_postgres()
        with databases.postgres(stack, run="images"):  # creates and migrates the four databases (from the host)
            subprocess.run([*COMPOSE, "up", "-d"], cwd=REPO, env=env, check=True)
            for digit in PORTS:
                image_check.wait_for_healthz(f"http://localhost:{HTTP_PREFIX[stack]}{digit}/healthz", seconds=180)
            print("== every container answers /healthz; smoke test", flush=True)
            done = subprocess.run([sys.executable, "-m", "pytest", "tests/e2e/test_smoke.py", "-q"], cwd=REPO,
                                  env=os.environ | {"STACK": stack})
            if done.returncode != 0:
                raise RuntimeError("tests/e2e/test_smoke.py failed")
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"RED {exc}", flush=True)
        subprocess.run([*COMPOSE, "logs", "--tail", "40"], cwd=REPO, env=env)
        return 1
    finally:
        subprocess.run([*COMPOSE, "down", "-v"], cwd=REPO, env=env, capture_output=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
