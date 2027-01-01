"""Check commands: `verify.py [logic | phase P<n>] [--api-only]`. STACK=python|java (default python)."""
import contextlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import uuid

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import databases  # noqa: E402
import gen_proto  # noqa: E402
from dev import PORT_BASE, Stack, start_stack  # noqa: E402
from probes import failover, xff_spoof  # noqa: E402

UI = REPO / "ui-web"
HAS_UI = (UI / "package.json").exists()
JAVA = os.environ.get("STACK", "python") == "java"


def step(name: str, cmd: list[str], cwd: pathlib.Path = REPO) -> None:
    print(f"== {name}", flush=True)
    code = subprocess.run(cmd, cwd=cwd).returncode
    if code != 0 and not (code == 5 and cmd[1:3] == ["-m", "pytest"]):  # 5 = no tests collected
        print(f"FAILED: {name} (exit {code})")
        sys.exit(code)


def pytest(name: str, path: str) -> None:
    if not list((REPO / path).rglob("test_*.py")):
        print(f"== {name} (skipped: no tests)")
        return
    step(name, [sys.executable, "-m", "pytest", path, "-q"])


def npm_run(*args: str) -> list[str]:
    npm = shutil.which("npm")
    if not npm:
        sys.exit("npm not found on PATH")
    return [npm, *args]


def npx_playwright(path: str) -> list[str]:
    npx = shutil.which("npx")
    if not npx:
        sys.exit("npx not found on PATH")
    return [npx, "playwright", "test", path, "--pass-with-no-tests"]


def logic() -> None:
    if JAVA:
        wrapper = REPO / "1java" / ("gradlew.bat" if os.name == "nt" else "gradlew")
        step("java unit tests", [str(wrapper), "test"], REPO / "1java")
    else:
        step("unit tests", [sys.executable, "-m", "pytest", "2python/tests/unit", "-q"])
    if HAS_UI:
        step("ui typecheck", npm_run("run", "typecheck"), UI)
        step("ui unit tests", npm_run("test"), UI)


@contextlib.contextmanager
def fresh_databases(stack: str | None = None):
    """Point the stack under test at empty databases: SQLite files in a temp folder, or with DB=postgres new Postgres
    databases that are dropped again; no stack's own `.data/` is touched."""
    java = JAVA if stack is None else stack == "java"
    if databases.postgres_wanted():
        with databases.postgres("java" if java else "python"):
            yield
        return
    with tempfile.TemporaryDirectory(prefix="sequoia-verify-", ignore_cleanup_errors=True) as tmp:
        folder = pathlib.Path(tmp).as_posix()
        scheme = "jdbc:sqlite:" if java else "sqlite+aiosqlite:///"
        names = {"USER_DB_URL": "user", "BOOKING_DB_URL": "booking", "FLEET_DB_URL": "fleet",
                 "PAYMENT_DB_URL": "payment"}
        saved = {k: os.environ.get(k) for k in names}
        os.environ.update({k: f"{scheme}{folder}/{v}.db" for k, v in names.items()})
        try:
            yield
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


STAFF_PASSWORD = "correct horse battery"  # the P5 acceptance tests sign in with it (tests/acceptance/conftest.py PASSWORD)


def _seed_account(stack: Stack, role: str, email: str | None) -> None:
    """Register an account, then restart user-service with SEED_<role>_EMAIL, which gives it the role (cards P5 D7, P6 D6)."""
    if not stack.owns("user-service"):  # before any request: its database is not ours
        sys.exit(f"the {role.lower()} account needs a user-service of this run, but the one on this port is reused (SEQUOIA_REUSE=1).\n"
                 "Stop it, or run without SEQUOIA_REUSE while no other stack is on these ports.")
    email = email or f"{role.lower()}-{uuid.uuid4().hex[:12]}@example.com"
    base = PORT_BASE[os.environ.get("STACK", "python")]
    query = "mutation($e: String!, $p: String!) { register(email: $e, password: $p) { user { id } } }"
    request = urllib.request.Request(f"http://localhost:{base + 2}/graphql", headers={"content-type": "application/json"},
                                     data=json.dumps({"query": query, "variables": {"e": email, "p": STAFF_PASSWORD}}).encode())
    with urllib.request.urlopen(request, timeout=20) as r:
        body = json.load(r)
    if body.get("errors"):
        sys.exit(f"could not register the {role.lower()} account: {body}")
    os.environ[f"SEED_{role}_EMAIL"] = email  # also read by the acceptance tests
    print(f"== seed the {role.lower()} account (restart user-service)", flush=True)
    stack.stop("user-service")
    stack.start("user-service", {"APP_ENV": "local"})  # the promotion works in local only, and this shell may say dev


def seed_staff(stack: Stack, email: str | None = None) -> None:
    _seed_account(stack, "STAFF", email)


def seed_admin(stack: Stack, email: str | None = None) -> None:
    _seed_account(stack, "ADMIN", email)


def main(argv: list[str]) -> None:
    api_only = "--api-only" in argv
    args = [a for a in argv if a != "--api-only"]
    mode = args[0] if args else "all"
    if mode not in ("all", "logic", "phase") or (mode == "phase" and len(args) != 2):
        sys.exit("usage: verify.py [logic | phase P<n>] [--api-only]")
    postgres = databases.postgres_wanted()
    gen_proto.generate()
    logic()
    if mode != "logic":
        os.environ["NO_SHOW_GRACE_HOURS"] = "24"  # the P5 tests are written for the default, whatever this shell has set
        playwright = HAS_UI and not api_only
        if postgres and mode == "phase" and not JAVA:
            os.environ.setdefault("PG_URL", databases.DEFAULT_PG_URL)
            pytest("database tests", "2python/tests/db")
        with fresh_databases(), start_stack(os.environ.get("STACK", "python")) as stack:
            if mode == "phase" and int(args[1].lstrip("Pp")) >= 5:
                seed_staff(stack)
            if mode == "phase" and int(args[1].lstrip("Pp")) >= 6:
                seed_admin(stack)
            pytest("e2e api tests", "tests/e2e")
            if playwright:
                step("e2e browser tests", npx_playwright("tests/e2e"))
            if mode == "phase":
                last = int(args[1].lstrip("Pp"))
                if last >= 3 and failover.check_owned(stack):  # say so now, not after all the acceptance tests
                    print("FAILED: upstream failover")
                    print("\n".join(failover.check_owned(stack)))
                    sys.exit(1)
                for k in range(last + 1):
                    if k == 8 and not postgres:  # Postgres and Redis behaviour: nothing to test on SQLite
                        print("== acceptance P8 (needs DB=postgres: not run)", flush=True)
                        continue
                    pytest(f"acceptance P{k} api", f"tests/acceptance/P{k}")
                    if playwright:
                        step(f"acceptance P{k} browser", npx_playwright(f"tests/acceptance/P{k}/"))
                if last >= 3:
                    print("== upstream failover", flush=True)
                    problems = failover.run(stack)
                    if problems:
                        print("FAILED: upstream failover")
                        print("\n".join(problems))
                        sys.exit(1)
                    print("== forged X-Forwarded-For", flush=True)
                    problems = xff_spoof.run(stack)
                    if problems:
                        print("FAILED: forged X-Forwarded-For")
                        print("\n".join(problems))
                        sys.exit(1)
    print("VERIFY OK")


if __name__ == "__main__":
    main(sys.argv[1:])
