"""SQLite transactions that take the write lock first (fleet-service's holds, payment-service's ledger)."""
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine

# Execution option that makes a SQLite transaction start with BEGIN IMMEDIATE (take the write lock first).
IMMEDIATE = {"sqlite_begin_immediate": True}


def emit_own_begin(engine: AsyncEngine) -> None:
    """Python/FastAPI-specific: pysqlite/aiosqlite defer BEGIN; take it over so a transaction can use BEGIN IMMEDIATE.

    Recipe from the SQLAlchemy SQLite docs ("Serializable isolation / Savepoints / Transactional DDL").
    The busy timeout stays at the driver default of 5 s.
    """

    @event.listens_for(engine.sync_engine, "connect")
    def _no_driver_begin(dbapi_connection, _record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine.sync_engine, "begin")
    def _begin(conn):
        immediate = conn.get_execution_options().get("sqlite_begin_immediate")
        conn.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")
