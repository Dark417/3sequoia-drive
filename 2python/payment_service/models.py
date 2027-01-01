from datetime import datetime

from sqlalchemy import Index, String, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from sequoia_common.db_types import BigId, UtcDateTime


class Base(DeclarativeBase):
    pass


_ENDS = text("kind IN ('CAPTURE', 'VOID')")


class LedgerEntry(Base):
    """One step of a simulated payment. Rows are only ever added (contracts/proto/payment/v1/payment.proto)."""

    __tablename__ = "ledger_entries"
    __table_args__ = (  # an authorization ends at most once
        Index("ux_ledger_entries_end", "authorization_key", unique=True, sqlite_where=_ENDS, postgresql_where=_ENDS),
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True)  # the order they were written
    key: Mapped[str] = mapped_column("entry_key", String, unique=True)  # KEY is an SQL keyword
    reservation_id: Mapped[str] = mapped_column(String, index=True)
    kind: Mapped[str]  # AUTHORIZE, CAPTURE, CHARGE, VOID, and from P10 HOST_EARNING and PLATFORM_FEE
    amount_cents: Mapped[int]
    authorization_key: Mapped[str | None]  # what a CAPTURE, CHARGE or VOID is about; null on AUTHORIZE, and on a CHARGE without one
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    host_id: Mapped[str | None] = mapped_column(String, index=True)  # P10: on HOST_EARNING and PLATFORM_FEE rows only
