"""[SWITCH: LOCK_WAIT] How long a statement waits for another writer's lock on dev Postgres (P8): 5 s, SQLite's busy timeout on
local. Without it a writer waits as long as the holder keeps its transaction open."""
from sqlalchemy.engine import make_url

LOCK_WAIT_MILLISECONDS = 5000


def engine_options(url: str) -> dict:
    """Keyword arguments for create_async_engine(url); none for SQLite."""
    if make_url(url).get_backend_name() != "postgresql":
        return {}
    return {"connect_args": {"server_settings": {"lock_timeout": str(LOCK_WAIT_MILLISECONDS)}}}
