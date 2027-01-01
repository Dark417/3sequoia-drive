"""Make or update the Postgres tables of one service: `migrate.py <user|fleet|booking|payment> <url>`.

The url is postgresql://user:password@host:port/database. Flyway (1java/migrate) applies infra/db/migrations/<service>/.
"""
import os
import pathlib
import subprocess
import sys
from urllib.parse import unquote, urlsplit, urlunsplit

REPO = pathlib.Path(__file__).resolve().parents[1]
MIGRATIONS = REPO / "infra" / "db" / "migrations"
SERVICES = ("user", "fleet", "booking", "payment")


def flyway_env(service: str, url: str) -> dict[str, str]:
    """What 1java/migrate reads. An error never repeats the url: it holds the password."""
    if service not in SERVICES:
        raise ValueError(f"unknown service {service!r}: one of {', '.join(SERVICES)}")
    parts = urlsplit(url)
    if parts.scheme != "postgresql" or not parts.hostname or not parts.username or not parts.path.strip("/"):
        raise ValueError("the url must be postgresql://user:password@host:port/database")
    server = parts.netloc.rpartition("@")[2]
    return {
        "MIGRATE_URL": "jdbc:" + urlunsplit(("postgresql", server, parts.path, parts.query, "")),
        "MIGRATE_USER": unquote(parts.username),
        "MIGRATE_PASSWORD": unquote(parts.password or ""),
        "MIGRATE_DIR": (MIGRATIONS / service).as_posix(),
    }


def migrate(service: str, url: str) -> None:
    """Apply what is missing; a second run changes nothing. CalledProcessError when Flyway fails."""
    wrapper = REPO / "1java" / ("gradlew.bat" if os.name == "nt" else "gradlew")
    subprocess.run([str(wrapper), "-q", ":migrate:run"], cwd=REPO / "1java", env=os.environ | flyway_env(service, url), check=True)


def main(argv: list[str]) -> None:
    if len(argv) != 2:
        sys.exit("usage: migrate.py <user|fleet|booking|payment> <postgresql://user:password@host:port/database>")
    try:
        migrate(*argv)
    except ValueError as e:
        sys.exit(str(e))
    except subprocess.CalledProcessError as e:
        sys.exit(f"FAILED: the migration of {argv[0]} (exit {e.returncode})")


if __name__ == "__main__":
    main(sys.argv[1:])
