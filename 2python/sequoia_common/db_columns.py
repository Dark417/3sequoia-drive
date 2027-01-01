"""Add columns and indexes that a newer version declares to tables an older version created (P5: both are only ever added)."""
from sqlalchemy import Connection, MetaData, inspect
from sqlalchemy.schema import CreateColumn


def add_missing_columns(conn: Connection, metadata: MetaData) -> None:
    """Run right after create_all, which never changes an existing table. A NOT NULL column needs a server_default."""
    existing = inspect(conn)
    for table in metadata.sorted_tables:
        have = {c["name"] for c in existing.get_columns(table.name)}
        for column in table.columns:
            if column.name not in have:
                ddl = CreateColumn(column).compile(dialect=conn.dialect)
                conn.exec_driver_sql(f"ALTER TABLE {table.name} ADD COLUMN {ddl}")


def require_tables(conn: Connection, metadata: MetaData, service: str) -> None:
    """Postgres (P8): a service creates and changes no table there; scripts/migrate.py does."""
    missing = sorted(set(metadata.tables) - set(inspect(conn).get_table_names()))
    if missing:
        raise RuntimeError(f"the database {conn.engine.url.database!r} lacks the tables {', '.join(missing)}: run "
                           f"`python scripts/migrate.py {service} postgresql://user:password@host:port/{conn.engine.url.database}`")


def add_missing_indexes(conn: Connection, metadata: MetaData) -> None:
    """After add_missing_columns, for the same reason."""
    for table in metadata.sorted_tables:
        for index in table.indexes:
            index.create(conn, checkfirst=True)
