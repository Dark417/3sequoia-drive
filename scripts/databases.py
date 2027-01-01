"""`DB=sqlite` (default) or `DB=postgres`, and the Postgres databases dev.py, verify.py and the probes use (Tasks 13.1)."""
import asyncio
import contextlib
import os
import sys
import uuid
from urllib.parse import quote, unquote, urlsplit

import migrate

DEFAULT_PG_URL = "postgresql://sequoia:sequoia@localhost:5432/postgres"
DEFAULT_REDIS_URL = "redis://localhost:6379/15"


def postgres_wanted() -> bool:
    db = os.environ.get("DB") or "sqlite"
    if db not in ("sqlite", "postgres"):
        sys.exit(f"usage: DB=sqlite|postgres (default sqlite), not {db!r}")
    return db == "postgres"


def database_name(run: str, service: str) -> str:
    return f"sequoia_{run}_{service}"


def service_url(stack: str, pg_url: str, name: str) -> str:
    """What a service of that stack reads: the same server and role as PG_URL, its own database as the path."""
    parts = urlsplit(pg_url)
    if stack != "java":
        return f"postgresql+asyncpg://{parts.netloc}/{name}"
    server = parts.netloc.rpartition("@")[2]
    user, password = (quote(unquote(x or ""), safe="") for x in (parts.username, parts.password))
    return f"jdbc:postgresql://{server}/{name}?user={user}&password={password}"


async def _admin(pg_url: str, statement: str, *args):
    import asyncpg

    connection = await asyncpg.connect(pg_url)
    try:
        return await connection.fetchval(statement, *args)
    finally:
        await connection.close()


def admin(pg_url: str, statement: str, *args):
    return asyncio.run(_admin(pg_url, statement, *args))


@contextlib.contextmanager
def postgres(stack: str, run: str | None = None):
    """The four databases, migrated, and the environment that points the stack at them.

    Without `run`: new databases with a name of this run only, dropped at the end (those it created, no other).
    With `run` (dev.py: "dev"): fixed names, created when missing, never dropped.
    """
    pg_url = os.environ.get("PG_URL") or DEFAULT_PG_URL
    try:
        migrate.flyway_env("user", pg_url)  # a malformed PG_URL stops here, before anything is created
    except ValueError:
        sys.exit("PG_URL must be postgresql://user:password@host:port/database")
    keep, run = run is not None, run or uuid.uuid4().hex[:8]
    env = {"PG_URL": pg_url, "REDIS_URL": os.environ.get("REDIS_URL") or DEFAULT_REDIS_URL, "GATEWAY_RL_STORE": os.environ.get("GATEWAY_RL_STORE") or "redis"}
    saved, created = {}, []
    try:
        for service in migrate.SERVICES:
            name = database_name(run, service)
            if not (keep and admin(pg_url, "SELECT 1 FROM pg_database WHERE datname = $1", name)):
                admin(pg_url, f'CREATE DATABASE "{name}"')
                created.append(name)
            print(f"== migrate {name}", flush=True)
            migrate.migrate(service, service_url("python", pg_url, name).replace("+asyncpg", ""))
            env[f"{service.upper()}_DB_URL"] = service_url(stack, pg_url, name)
        saved = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if not keep:
            for name in created:
                admin(pg_url, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
