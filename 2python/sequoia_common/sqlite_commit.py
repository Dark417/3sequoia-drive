"""A COMMIT that SQLite refuses (SQLITE_BUSY: another connection is in the middle of a read) leaves the transaction open."""
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine


def drop_connection_on_failed_commit(engine: AsyncEngine) -> None:
    """Python/FastAPI-specific: after a failed commit SQLAlchemy puts the connection back into the pool without a rollback, and the
    next user's commit would write what the failed one was refused. Closing the connection rolls it back (review PR #12, round 5)."""

    @event.listens_for(engine.sync_engine, "handle_error")
    def _drop(context):
        if context.statement is None and context.connection is not None:  # no statement: BEGIN, COMMIT or ROLLBACK
            context.is_disconnect = True
            context.invalidate_pool_on_disconnect = False  # only this connection
