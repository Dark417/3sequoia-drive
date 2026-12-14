"""Check commands: `verify.py [logic | phase P<n>] [--api-only]`. STACK=python|java (default python)."""
import os
import pathlib
import shutil
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import gen_proto  # noqa: E402
from dev import start_stack  # noqa: E402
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


def main(argv: list[str]) -> None:
    api_only = "--api-only" in argv
    args = [a for a in argv if a != "--api-only"]
    mode = args[0] if args else "all"
    if mode not in ("all", "logic", "phase") or (mode == "phase" and len(args) != 2):
        sys.exit("usage: verify.py [logic | phase P<n>] [--api-only]")
    gen_proto.generate()
    logic()
    if mode != "logic":
        shutil.rmtree(REPO / "2python" / ".data", ignore_errors=True)
        playwright = HAS_UI and not api_only
        with start_stack(os.environ.get("STACK", "python")) as stack:
            if JAVA:
                # The Java services only answer /healthz so far (P4-F1-T2): e2e and acceptance need GraphQL.
                # Starting the stack above is the check; each Java task turns its tests on as it lands.
                print("== e2e and acceptance tests (skipped for STACK=java: no GraphQL yet)")
            else:
                pytest("e2e api tests", "tests/e2e")
                if playwright:
                    step("e2e browser tests", npx_playwright("tests/e2e"))
            if mode == "phase" and not JAVA:
                last = int(args[1].lstrip("Pp"))
                if last >= 3 and failover.check_owned(stack):  # say so now, not after all the acceptance tests
                    print("FAILED: upstream failover")
                    print("\n".join(failover.check_owned(stack)))
                    sys.exit(1)
                for k in range(last + 1):
                    pytest(f"acceptance P{k} api", f"tests/acceptance/P{k}")
                    if playwright:
                        step(f"acceptance P{k} browser", npx_playwright(f"tests/acceptance/P{k}"))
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
