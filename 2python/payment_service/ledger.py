"""The only place that writes ledger_entries (contracts/proto/payment/v1/payment.proto). Rows are added, never changed.

Every call is one transaction that takes its lock first (_writing), then reads what is there and writes, so of two calls at the
same time the second sees the first one's rows.
"""
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from payment_service.models import LedgerEntry
from sequoia_common.sqlite_tx import IMMEDIATE

PER_PAGE = 500
ENDS = ("CAPTURE", "VOID")


class KeyReusedError(Exception):
    """The key was used before for something else."""


class NotPossibleError(Exception):
    """The key is closed, or the authorization has ended in another way."""


class UnknownAuthorizationError(Exception):
    pass


@asynccontextmanager
async def _writing(sessions: async_sessionmaker[AsyncSession], *keys: str | None):
    """local SQLite: BEGIN IMMEDIATE, one writer at a time. dev Postgres (P8): an advisory lock per key until the transaction ends;
    a row lock cannot do it, the row of a new key is not there yet. Sorted, so two calls with the same keys never deadlock."""
    async with sessions() as session:
        connection = await session.connection(execution_options=IMMEDIATE)
        if connection.dialect.name == "postgresql":
            for key in sorted({_lock_name(k) for k in keys if k is not None}):
                await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
        yield session
        await session.commit()


async def _row(session: AsyncSession, key: str) -> LedgerEntry | None:
    return await session.scalar(select(LedgerEntry).where(LedgerEntry.key == key))


async def _charged_under(session: AsyncSession, key: str) -> bool:
    """A Capture without an authorization writes only "<key>:charge", and its key is used all the same (PR #14 round 3)."""
    return await _row(session, f"{key}:charge") is not None


DERIVED = {":charge": "CHARGE", ":void": "VOID", ":host": "HOST_EARNING", ":fee": "PLATFORM_FEE"}


def _lock_name(key: str) -> str:
    """A key and the keys derived from it share one lock: _clashes and _used read across them."""
    while suffix := next((s for s in DERIVED if key.endswith(s)), None):
        key = key[: -len(suffix)]
    return key


async def _clashes(session: AsyncSession, key: str) -> bool:
    """A caller key and a derived key ("<key>:charge", "<key>:void", P10 "<key>:host", "<key>:fee") are never the same row, in either order (PR #14 round 4)."""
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
    async with _writing(sessions, key) as session:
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


@dataclass(frozen=True)
class Captured:
    captured_cents: int
    charged_cents: int  # beyond the authorization
    platform_fee_cents: int = 0  # P10, cards D2, D3: only when the vehicle has a host
    host_earning_cents: int = 0


def platform_fee(share_base_cents: int, fee_percent: int) -> int:
    """Card D2: rounded half up; the host's earning is what is left (share base - fee)."""
    return (share_base_cents * fee_percent + 50) // 100


async def capture(sessions: async_sessionmaker[AsyncSession], key: str, reservation_id: str, authorization_key: str | None, amount_cents: int,
                  now: datetime, host_id: str | None = None, share_base_cents: int = 0, fee_percent: int = 0) -> Captured:
    """CAPTURE and CHARGE, and with a host's share base above 0 its HOST_EARNING and PLATFORM_FEE, all in one transaction."""
    charge_key, host_key, fee_key = f"{key}:charge", f"{key}:host", f"{key}:fee"
    async with _writing(sessions, key, authorization_key) as session:
        rows = (await session.scalars(select(LedgerEntry).where(LedgerEntry.key.in_((key, charge_key, host_key, fee_key))))).all()
        if rows:
            done = {r.kind: r.amount_cents for r in rows}
            share = (done.get("HOST_EARNING", 0) + done.get("PLATFORM_FEE", 0), next((r.host_id for r in rows if r.host_id), None))
            expected = {(key, "CAPTURE"), (charge_key, "CHARGE"), (host_key, "HOST_EARNING"), (fee_key, "PLATFORM_FEE")}
            if (done.get("CAPTURE", 0) + done.get("CHARGE", 0) != amount_cents or any((r.key, r.kind) not in expected for r in rows)
                    or any((r.reservation_id, r.authorization_key) != (reservation_id, authorization_key) for r in rows)
                    or share != ((share_base_cents, host_id) if share_base_cents > 0 else (0, None))):
                raise KeyReusedError(key)
            return Captured(done.get("CAPTURE", 0), done.get("CHARGE", 0), done.get("PLATFORM_FEE", 0), done.get("HOST_EARNING", 0))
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
            await session.flush()
        fee = earning = 0
        if share_base_cents > 0:
            if await _used(session, host_key) or await _used(session, fee_key):
                raise KeyReusedError(key)
            fee = platform_fee(share_base_cents, fee_percent)
            earning = share_base_cents - fee
            for k, kind, cents in ((fee_key, "PLATFORM_FEE", fee), (host_key, "HOST_EARNING", earning)):
                session.add(LedgerEntry(key=k, reservation_id=reservation_id, kind=kind, amount_cents=cents, authorization_key=authorization_key,
                                        created_at=now, host_id=host_id))
        return Captured(captured, amount_cents - captured, fee, earning)


async def void(sessions: async_sessionmaker[AsyncSession], authorization_key: str, reservation_id: str, now: datetime) -> None:
    """Also before the authorization is there: the row (amount 0) closes its key."""
    async with _writing(sessions, authorization_key) as session:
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


async def entries(sessions: async_sessionmaker[AsyncSession], reservation_id: str, after: int = 0) -> tuple[list[LedgerEntry], int | None]:
    """One page in the order they were written, and `after` of the next page (None: last)."""
    async with sessions() as session:
        rows = list(await session.scalars(select(LedgerEntry).where(
            LedgerEntry.reservation_id == reservation_id, LedgerEntry.amount_cents > 0, LedgerEntry.id > after).order_by(LedgerEntry.id).limit(PER_PAGE)))
    return rows, rows[-1].id if len(rows) == PER_PAGE else None


async def open_authorizations(sessions: async_sessionmaker[AsyncSession], created_before: datetime, after: int) -> tuple[list[LedgerEntry], int | None]:
    """One page in the order they were written, and `after` of the next page (None: last)."""
    end = aliased(LedgerEntry)
    async with sessions() as session:
        rows = list(await session.scalars(select(LedgerEntry).where(
            LedgerEntry.id > after, LedgerEntry.kind == "AUTHORIZE", LedgerEntry.created_at < created_before,
            ~exists().where(end.authorization_key == LedgerEntry.key, or_(end.kind == "CAPTURE", end.kind == "VOID")),
        ).order_by(LedgerEntry.id).limit(PER_PAGE)))
    return rows, rows[-1].id if len(rows) == PER_PAGE else None


@dataclass(frozen=True)
class HostEarning:
    reservation_id: str
    platform_fee_cents: int
    host_earning_cents: int
    created_at: datetime


async def host_earnings(sessions: async_sessionmaker[AsyncSession], host_id: str, before: int | None) -> tuple[list[HostEarning], int | None]:
    """P10: one page of a host's captures, newest first, and `before` of the next page (None: last). Two queries a page."""
    async with sessions() as session:
        stmt = select(LedgerEntry).where(LedgerEntry.host_id == host_id, LedgerEntry.kind == "HOST_EARNING")
        if before is not None:
            stmt = stmt.where(LedgerEntry.id < before)
        earned = list(await session.scalars(stmt.order_by(LedgerEntry.id.desc()).limit(PER_PAGE)))
        fee_keys = [e.key.removesuffix(":host") + ":fee" for e in earned]
        fees = {r.key: r.amount_cents for r in await session.scalars(select(LedgerEntry).where(LedgerEntry.key.in_(fee_keys)))} if earned else {}
    page = [HostEarning(e.reservation_id, fees[k], e.amount_cents, e.created_at) for e, k in zip(earned, fee_keys)]
    return page, earned[-1].id if len(earned) == PER_PAGE else None
