"""Start the local stack for a STACK (python|java). `python scripts/dev.py` runs it until Ctrl+C."""
import contextlib
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import databases  # noqa: E402
import gen_proto  # noqa: E402
PORT_BASE = {"python": 9080, "java": 8080}
STARTUP_SECONDS = 30
APP_ENV = {"APP_ENV": os.environ.get("APP_ENV", "local")}  # user-service: SEED_STAFF_EMAIL and SEED_ADMIN_EMAIL work in local only


def _responds(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def _stop(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":  # kill the whole tree (npm -> node -> vite)
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    else:
        import signal

        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def api_gateway_cmd(port: int) -> list[str]:
    """How api-gateway is started; dev.py and the probe `probes/xff_spoof.py` both use it (review PR #2, finding 2)."""
    # --no-proxy-headers: uvicorn otherwise trusts X-Forwarded-For from 127.0.0.1 and ::1 and puts it in
    # request.client.host, the anonymous rate-limit key; any local client could forge it (Design Doc 4.9).
    return [sys.executable, "-m", "uvicorn", "api_gateway.main:app", "--host", "localhost", "--port", str(port),
            "--no-proxy-headers"]


def _java_services() -> list[dict]:
    """The Java stack: build the boot jars once with the Gradle wrapper, then `java -jar` each (never bootRun)."""
    java = REPO / "1java"
    wrapper = str(java / ("gradlew.bat" if os.name == "nt" else "gradlew"))
    print("== gradlew bootJar", flush=True)
    if subprocess.run([wrapper, "bootJar", "-q"], cwd=java).returncode != 0:
        raise SystemExit("gradlew bootJar failed")
    base = PORT_BASE["java"]
    # Registered as each service lands.
    services = [{
        "name": name,
        "url": f"http://localhost:{base + offset}/healthz",
        "cmd": ["java", "-jar", f"{name}/build/libs/{name}.jar"],
        "cwd": java,
        "env": {},
    } for name, offset in (("local-cache", 9), ("fleet-service", 3), ("booking-service", 4),
                           ("user-service", 2), ("payment-service", 6), ("api-gateway", 0))]
    # The secret lives only in this process and its children's environment: never printed, never written.
    jwt = {"JWT_SECRET": os.environ.get("JWT_SECRET") or secrets.token_hex(32)}
    services[1]["env"] = {"USER_GRPC_TARGET": "localhost:50052", **jwt}  # fleet-service: the Admin operations (P6); P9: listMyVehicle asks for the profile
    services[2]["env"] = {"USER_GRPC_TARGET": "localhost:50052", "PAYMENT_GRPC_TARGET": "localhost:50055", **jwt}  # booking-service: the signed-in customer
    services[3]["env"] = {"LOCAL_CACHE_URL": f"http://localhost:{base + 9}", "USER_GRPC_PORT": "50052", **APP_ENV, **jwt}  # user-service: login counter
    services[4]["env"] = {"PAYMENT_GRPC_PORT": "50055"}
    services[-1]["env"] = {"GATEWAY_UPSTREAMS": f"http://localhost:{base + 1},http://localhost:{base + 5}",
                           "LOCAL_CACHE_URL": f"http://localhost:{base + 9}", **jwt}
    return (services + _graphql_gateways(base, base + 3, base + 4, base + 2)
            + _ui_web(f"http://localhost:{base}"))


def _graphql_gateways(base: int, fleet_port: int, booking_port: int, user_port: int) -> list[dict]:
    """graphql-gateway and its replica B (shared by both stacks): they compose from contracts/, call the subgraphs."""
    gateway = REPO / "graphql-gateway"
    npm, npx, node = (shutil.which(x) for x in ("npm", "npx", "node"))
    if not (npm and npx and node):
        raise SystemExit("node, npm and npx must be on PATH (needed for graphql-gateway)")
    if not (gateway / "node_modules").exists():
        raise SystemExit("graphql-gateway has no node_modules: run `cd graphql-gateway && npm install`")
    subgraphs = {"FLEET_URL": f"http://localhost:{fleet_port}", "BOOKING_URL": f"http://localhost:{booking_port}",
                 "USER_URL": f"http://localhost:{user_port}"}
    services = []
    for name, port in (("graphql-gateway", base + 1), ("graphql-gateway-b", base + 5)):
        services.append({
            "name": name,
            "url": f"http://localhost:{port}/healthz",
            "cmd": [npx, "hive-gateway", "supergraph", "--host", "localhost", "--port", str(port)],
            "cwd": gateway,
            "env": subgraphs,
        })
    # compose.mjs must finish before either replica reads supergraph.graphql; both read the same file
    services[0]["prepare"] = [node, "compose.mjs"]
    return services


def _ui_web(graphql_target: str) -> list[dict]:
    npm = shutil.which("npm")
    ui_port = os.environ.get("UI_PORT", "5173")  # set UI_PORT when another project holds 5173
    if not (REPO / "ui-web" / "package.json").exists():
        return []
    return [{
        "name": "ui-web",
        "url": f"http://localhost:{ui_port}/",
        "cmd": [npm, "run", "dev", "--", "--port", ui_port, "--strictPort"],
        "cwd": REPO / "ui-web",
        "env": {"GRAPHQL_TARGET": graphql_target},
    }]


def _services(stack: str) -> list[dict]:
    if stack == "java":
        return _java_services()
    if stack != "python":
        raise SystemExit(f"unknown STACK {stack!r}; use python or java")
    fleet_port = PORT_BASE[stack] + 3
    user_port = PORT_BASE[stack] + 2
    payment_port = PORT_BASE[stack] + 6
    # The secret lives only in this process and its children's environment: never printed, never written.
    jwt = {"JWT_SECRET": os.environ.get("JWT_SECRET") or secrets.token_hex(32)}
    cache_port = PORT_BASE[stack] + 9
    services = [{
        "name": "local-cache",
        "url": f"http://localhost:{cache_port}/healthz",
        "cmd": [sys.executable, "-m", "uvicorn", "local_cache.main:app", "--host", "localhost", "--port", str(cache_port)],
        "cwd": REPO / "2python",
        "env": {},
    }, {
        "name": "fleet-service",
        "url": f"http://localhost:{fleet_port}/healthz",
        # --host localhost binds 127.0.0.1 and ::1; on Windows "localhost" resolves to ::1 first,
        # and a server on 127.0.0.1 only costs every client a 2 s fallback.
        "cmd": [sys.executable, "-m", "uvicorn", "fleet_service.main:app", "--host", "localhost", "--port", str(fleet_port)],
        "cwd": REPO / "2python",
        "env": {"FLEET_GRPC_PORT": "50063", "USER_GRPC_TARGET": "localhost:50062", **jwt},  # P9: listMyVehicle asks for the profile
    }, {
        "name": "payment-service",
        "url": f"http://localhost:{payment_port}/healthz",
        "cmd": [sys.executable, "-m", "uvicorn", "payment_service.main:app", "--host", "localhost", "--port", str(payment_port)],
        "cwd": REPO / "2python",
        "env": {"PAYMENT_GRPC_PORT": "50065"},
    }, {
        "name": "booking-service",
        "url": f"http://localhost:{fleet_port + 1}/healthz",
        "cmd": [sys.executable, "-m", "uvicorn", "booking_service.main:app", "--host", "localhost", "--port", str(fleet_port + 1)],
        "cwd": REPO / "2python",
        "env": {"FLEET_GRPC_TARGET": "localhost:50063", "USER_GRPC_TARGET": "localhost:50062",
                "PAYMENT_GRPC_TARGET": "localhost:50065", **jwt},
    }, {
        "name": "user-service",
        "url": f"http://localhost:{user_port}/healthz",
        "cmd": [sys.executable, "-m", "uvicorn", "user_service.main:app", "--host", "localhost", "--port", str(user_port)],
        "cwd": REPO / "2python",
        "env": {"LOCAL_CACHE_URL": f"http://localhost:{cache_port}", "USER_GRPC_PORT": "50062", **APP_ENV, **jwt},
    }]
    services += _graphql_gateways(PORT_BASE[stack], fleet_port, fleet_port + 1, user_port)
    gateway_port, replica_b_port = PORT_BASE[stack] + 1, PORT_BASE[stack] + 5
    edge_port = PORT_BASE[stack]
    services.append({
        "name": "api-gateway",
        "url": f"http://localhost:{edge_port}/healthz",
        "cmd": api_gateway_cmd(edge_port),
        "cwd": REPO / "2python",
        "env": {"GATEWAY_UPSTREAMS": f"http://localhost:{gateway_port},http://localhost:{replica_b_port}",
                "LOCAL_CACHE_URL": f"http://localhost:{cache_port}", **jwt},
    })
    services += _ui_web(f"http://localhost:{edge_port}")
    return services


def _taken_message(svc: dict) -> str:
    """A server we did not start already answers on this service's port: say how to find it."""
    port = svc["url"].split(":")[2].split("/")[0]
    find = f"netstat -ano | findstr :{port}" if os.name == "nt" else f"lsof -i :{port}"
    return (f"{svc['name']}: something already answers at {svc['url']}. It may be a stale server with old code.\n"
            f"  Stop it first (find it with `{find}`), or set SEQUOIA_REUSE=1 to use it as it is.")


def _hide_passwords(text: str) -> str:
    """A service that cannot start may print its database URL (DB=postgres)."""
    return re.sub(r"(password=)[^&\s\"',]+|(://[^:/@\s]+:)[^@/\s]+(?=@)", lambda m: (m[1] or m[2]) + "***", text)


class Stack:
    """The running services; `stop(name)` and `start(name)` take one down and bring it back (P3-6)."""

    def __init__(self, services: list[dict]):
        self._services = {svc["name"]: svc for svc in services}
        self._running: dict[str, tuple[subprocess.Popen, pathlib.Path]] = {}  # only what we started

    def start(self, name: str, env: dict[str, str] | None = None) -> None:
        """`env`: on top of the service's own, for this start only."""
        svc = self._services[name]
        if "prepare" in svc:
            done = subprocess.run(svc["prepare"], cwd=svc["cwd"], env={**os.environ, **svc["env"]},
                                  capture_output=True, text=True)
            if done.returncode != 0:
                print(f"{svc['name']}: composing the supergraph failed:")
                print(done.stdout + done.stderr)
                raise SystemExit(1)
        fd, log_name = tempfile.mkstemp(prefix=f"{svc['name']}-", suffix=".log")
        os.close(fd)  # Windows cannot delete a file that still has an open handle
        log = pathlib.Path(log_name)
        kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        with open(log, "wb") as out:
            proc = subprocess.Popen(
                svc["cmd"], cwd=svc["cwd"], env={**os.environ, **svc["env"], **(env or {})},
                stdout=out, stderr=subprocess.STDOUT, **kwargs,
            )
        self._running[name] = (proc, log)
        deadline = time.time() + STARTUP_SECONDS
        while not _responds(svc["url"]):
            if proc.poll() is not None or time.time() > deadline:
                print(f"{svc['name']} did not become ready within {STARTUP_SECONDS}s; its output:")
                print(_hide_passwords(log.read_text(errors="replace")))
                raise SystemExit(1)
            time.sleep(0.3)
        print(f"{svc['name']}: ready at {svc['url']}")

    def owns(self, name: str) -> bool:
        """True when this Stack started the service (False for one reused with SEQUOIA_REUSE=1)."""
        return name in self._running

    def stop(self, name: str) -> None:
        proc, log = self._running.pop(name)
        _stop(proc)
        with contextlib.suppress(OSError):  # a just-killed child can hold it briefly on Windows
            log.unlink(missing_ok=True)

    def stop_all(self) -> None:
        for name in reversed(list(self._running)):
            self.stop(name)


@contextlib.contextmanager
def start_stack(stack: str = "python"):
    """Start every service of the stack, wait until reachable, yield a Stack, stop what we started on exit."""
    gen_proto.generate()
    services = _services(stack)
    running = Stack(services)
    try:
        for svc in services:
            if _responds(svc["url"]):
                if os.environ.get("SEQUOIA_REUSE") != "1":
                    print(_taken_message(svc))
                    raise SystemExit(1)
                print(f"{svc['name']}: already running at {svc['url']}, reusing it (SEQUOIA_REUSE=1)")
                continue
            running.start(svc["name"])
        yield running
    finally:
        running.stop_all()


def dev_databases(stack: str):
    """DB=postgres: the fixed databases sequoia_dev_<service>, kept between runs. Else each service's own SQLite file."""
    return databases.postgres(stack, run="dev") if databases.postgres_wanted() else contextlib.nullcontext()


if __name__ == "__main__":
    name = os.environ.get("STACK", "python")
    with dev_databases(name), start_stack(name):
        print("ready")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
