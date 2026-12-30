"""The only place that writes ledger_entries (contracts/proto/payment/v1/payment.proto). Rows are added, never changed.

Every call is one BEGIN IMMEDIATE transaction: it reads what is there and writes with the write lock held, so of two calls at
the same time the second sees the first one's rows.
"""
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from payment_service.models import LedgerEntry
from sequoia_common.sqlite_tx import IMMEDIATE

ENTRIES_AT_MOST = PER_PAGE = 500
ENDS = ("CAPTURE", "VOID")


class KeyReusedError(Exception):
    """The key was used before for something else."""


class NotPossibleError(Exception):
    """The key is closed, or the authorization has ended in another way."""


class UnknownAuthorizationError(Exception):
    pass


@asynccontextmanager
async def _writing(sessions: async_sessionmaker[AsyncSession]):
    async with sessions() as session:
        await session.connection(execution_options=IMMEDIATE)
        yield session
        await session.commit()


async def _row(session: AsyncSession, key: str) -> LedgerEntry | None:
    return await session.scalar(select(LedgerEntry).where(LedgerEntry.key == key))


async def _charged_under(session: AsyncSession, key: str) -> bool:
    """A Capture without an authorization writes only "<key>:charge", and its key is used all the same (PR #14 round 3)."""
    return await _row(session, f"{key}:charge") is not None


DERIVED = {":charge": "CHARGE", ":void": "VOID"}


async def _clashes(session: AsyncSession, key: str) -> bool:
    """A caller key and a derived key ("<key>:charge", "<key>:void") are never the same row, in either order (PR #14 round 4)."""
    for suffix, kind in DERIVED.items():
        row = await _row(session, key + suffix)
        if row is not None and (row.kind != kind or kind == "VOID" and row.authorization_key != key):
            return True
        if key.endswith(suffix) and await _row(session, key[: -len(suffix)]) is not None:
            return True
    return False


async def _end_of(session: AsyncSession, authorization_key: str) -> LedgerEntry | None:
    return await session.scalar(select(LedgerEntry).where(LedgerEntry.authorization_key == authorization_key, LedgerEntry.kind.in_(ENDS)))


async def _used(session: AsyncSession, key: str) -> bool:
    """A caller used `key` as its own: a row of that name, a Capture without an authorization, or a Void (PR #14 round 6)."""
    return await _row(session, key) is not None or await _charged_under(session, key) or await _end_of(session, key) is not None


async def authorize(sessions: async_sessionmaker[AsyncSession], key: str, reservation_id: str, amount_cents: int, declined: bool, now: datetime) -> bool:
    """False: declined, and nothing is written."""
    async with _writing(sessions) as session:
        same = await _row(session, key)
        if same is not None:
            if (same.kind, same.reservation_id, same.amount_cents) != ("AUTHORIZE", reservation_id, amount_cents):
                raise KeyReusedError(key)
            return True
        if await _charged_under(session, key):
            raise KeyReusedError(key)
        if await _end_of(session, key) is not None:
            raise NotPossibleError(f"{key} was voided before")
        if await _clashes(session, key):
            raise KeyReusedError(key)
        if declined:
            return False
        session.add(LedgerEntry(key=key, reservation_id=reservation_id, kind="AUTHORIZE", amount_cents=amount_cents, created_at=now))
        return True


async def capture(sessions: async_sessionmaker[AsyncSession], key: str, reservation_id: str, authorization_key: str | None, amount_cents: int,
                  now: datetime) -> tuple[int, int]:
    """(captured, charged on top)."""
    charge_key = f"{key}:charge"
    async with _writing(sessions) as session:
        rows = (await session.scalars(select(LedgerEntry).where(LedgerEntry.key.in_((key, charge_key))))).all()
        if rows:
            done = {r.kind: r.amount_cents for r in rows}
            if (sum(done.values()) != amount_cents or any((r.key, r.kind) not in ((key, "CAPTURE"), (charge_key, "CHARGE")) for r in rows)
                    or any((r.reservation_id, r.authorization_key) != (reservation_id, authorization_key) for r in rows)):
                raise KeyReusedError(key)
            return done.get("CAPTURE", 0), done.get("CHARGE", 0)
        if await _clashes(session, key) or await _end_of(session, key) is not None:  # a Void closed the key before (PR #14 round 5)
            raise KeyReusedError(key)
        captured = 0
        if authorization_key is not None:
            authorized = await _row(session, authorization_key)
            if authorized is None or (authorized.kind, authorized.reservation_id) != ("AUTHORIZE", reservation_id):
                raise UnknownAuthorizationError(authorization_key)
            if await _end_of(session, authorization_key) is not None:
                raise NotPossibleError(f"{authorization_key} has ended")
            captured = min(amount_cents, authorized.amount_cents)
            session.add(LedgerEntry(key=key, reservation_id=reservation_id, kind="CAPTURE", amount_cents=captured,
                                    authorization_key=authorization_key, created_at=now))
            await session.flush()  # the ids keep the order: CAPTURE, then CHARGE
        if amount_cents > captured:
            if await _used(session, charge_key):  # nothing is written: the session is not committed
                raise KeyReusedError(key)
            session.add(LedgerEntry(key=charge_key, reservation_id=reservation_id, kind="CHARGE", amount_cents=amount_cents - captured,
                                    authorization_key=authorization_key, created_at=now))
        return captured, amount_cents - captured


async def void(sessions: async_sessionmaker[AsyncSession], authorization_key: str, reservation_id: str, now: datetime) -> None:
    """Also before the authorization is there: the row (amount 0) closes its key."""
    async with _writing(sessions) as session:
        authorized, end = await _row(session, authorization_key), await _end_of(session, authorization_key)
        for known in (authorized, end):
            if known is not None and known.reservation_id != reservation_id:
                raise KeyReusedError(authorization_key)
        if authorized is not None and authorized.kind != "AUTHORIZE" or authorized is None and await _charged_under(session, authorization_key):
            raise KeyReusedError(authorization_key)
        if end is not None:
            if end.kind == "CAPTURE":
                raise NotPossibleError(f"{authorization_key} is captured")
            return
        if await _clashes(session, authorization_key) or await _used(session, f"{authorization_key}:void"):
            raise KeyReusedError(authorization_key)
        session.add(LedgerEntry(key=f"{authorization_key}:void", reservation_id=reservation_id, kind="VOID",
                                amount_cents=authorized.amount_cents if authorized else 0, authorization_key=authorization_key, created_at=now))


async def entries(sessions: async_sessionmaker[AsyncSession], reservation_id: str) -> list[LedgerEntry]:
    async with sessions() as session:
        return list(await session.scalars(select(LedgerEntry).where(
            LedgerEntry.reservation_id == reservation_id, LedgerEntry.amount_cents > 0).order_by(LedgerEntry.id).limit(ENTRIES_AT_MOST)))


async def open_authorizations(sessions: async_sessionmaker[AsyncSession], created_before: datetime, after: int) -> tuple[list[LedgerEntry], int | None]:
    """One page in the order they were written, and `after` of the next page (None: last)."""
    end = aliased(LedgerEntry)
    async with sessions() as session:
        rows = list(await session.scalars(select(LedgerEntry).where(
            LedgerEntry.id > after, LedgerEntry.kind == "AUTHORIZE", LedgerEntry.created_at < created_before,
            ~exists().where(end.authorization_key == LedgerEntry.key, or_(end.kind == "CAPTURE", end.kind == "VOID")),
        ).order_by(LedgerEntry.id).limit(PER_PAGE)))
    return rows, rows[-1].id if len(rows) == PER_PAGE else None
