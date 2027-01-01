"""Read and change what a service has stored, past its API: a SQLite URL or a Postgres URL (`*_DB_URL`, either stack).

Statements use `?`. Times are `timestamp` without zone in UTC on Postgres and text on SQLite: rows come back in SQLite's text form.
"""
import asyncio
import itertools
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

TEXT = "%Y-%m-%d %H:%M:%S.%f"


def is_postgres(url: str) -> bool:
    return url.startswith(("postgresql", "jdbc:postgresql"))


def sqlite_file(url: str) -> str:
    return url.removeprefix("sqlite+aiosqlite:///").removeprefix("jdbc:sqlite:")


def numbered(statement: str) -> str:
    count = itertools.count(1)
    return re.sub(r"\?", lambda _: f"${next(count)}", statement)


async def _postgres(url: str, method: str, statement: str, args: list):
    import asyncpg

    connection = await asyncpg.connect(url.removeprefix("jdbc:").replace("+asyncpg", ""))
    try:
        return await getattr(connection, method)(numbered(statement), *args)
    finally:
        await connection.close()


def rows(url: str, query: str, params: tuple = ()) -> list[dict]:
    if is_postgres(url):
        found = asyncio.run(_postgres(url, "fetch", query, list(params)))
        return [{k: v.strftime(TEXT) if isinstance(v, datetime) else v for k, v in row.items()} for row in found]
    with closing(sqlite3.connect(f"file:{sqlite_file(url)}?mode=ro", uri=True, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(query, params)]


def execute(url: str, statement: str, params: tuple = ()) -> int:
    """Returns how many rows changed. A datetime parameter must be aware; it is stored as UTC."""
    if is_postgres(url):
        args = [p.astimezone(timezone.utc).replace(tzinfo=None) if isinstance(p, datetime) else p for p in params]
        return int(asyncio.run(_postgres(url, "execute", statement, args)).split()[-1])
    args = [p.astimezone(timezone.utc).strftime(TEXT) if isinstance(p, datetime) else p for p in params]
    with closing(sqlite3.connect(sqlite_file(url), timeout=10)) as db, db:
        return db.execute(statement, args).rowcount


def an_hour_older(url: str, table: str) -> None:
    older = "created_at - interval '1 hour'" if is_postgres(url) else "strftime('%Y-%m-%d %H:%M:%S.000000', created_at, '-1 hour')"
    execute(url, f"UPDATE {table} SET created_at = {older}")
