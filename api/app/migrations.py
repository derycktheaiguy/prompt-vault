"""Database schema migrations (Alembic) for Prompt Vault.

The api container calls `upgrade_database()` at startup. Two cases:

1. A database created by an older Prompt Vault build that used
   `Base.metadata.create_all()` has application tables but no
   `alembic_version` table. Its schema matches the baseline revision, so it is
   stamped at the baseline and then upgraded normally. No data is touched.
2. Every other database (empty, or already tracked by Alembic) is upgraded to
   the latest revision.

Operators can run the same logic by hand:
    python -m app.migrations upgrade
    python -m app.migrations current
"""
import argparse
import logging
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect
from sqlalchemy.engine import Connection

from app.database import Base, engine

logger = logging.getLogger("prompt_vault.migrations")

API_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = API_ROOT / "alembic.ini"
BASELINE_REVISION = "0001"


def _alembic_config(connection: Connection | None = None) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(API_ROOT / "migrations"))
    # Keep the application's own logging setup when called from inside the app.
    cfg.attributes["configure_logging"] = connection is None
    if connection is not None:
        cfg.attributes["connection"] = connection
    return cfg


def head_revision() -> str:
    script = ScriptDirectory.from_config(_alembic_config())
    head = script.get_current_head()
    if head is None:
        raise RuntimeError("No Alembic revisions found in api/migrations/versions.")
    return head


def current_revision(connection: Connection) -> str | None:
    return MigrationContext.configure(connection).get_current_revision()


def _is_legacy_unversioned(connection: Connection) -> bool:
    tables = set(inspect(connection).get_table_names())
    if "alembic_version" in tables:
        return False
    app_tables = set(Base.metadata.tables.keys())
    return bool(tables & app_tables)


def upgrade_database() -> str:
    """Brings the database schema to the latest revision. Returns that revision."""
    with engine.begin() as connection:
        cfg = _alembic_config(connection)
        if _is_legacy_unversioned(connection):
            logger.warning(
                "Database has Prompt Vault tables but no migration history. "
                "Stamping it at baseline revision %s before upgrading.",
                BASELINE_REVISION,
            )
            command.stamp(cfg, BASELINE_REVISION)
        command.upgrade(cfg, "head")
        revision = current_revision(connection)
    logger.info("Database schema is at revision %s", revision)
    return revision or ""


def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.migrations")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("upgrade", help="Upgrade the database to the latest schema revision")
    sub.add_parser("current", help="Print the database's current schema revision")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.command == "upgrade":
        print(upgrade_database())
        return 0
    with engine.connect() as connection:
        rev = current_revision(connection)
    print(rev or "(none)")
    return 0 if rev == head_revision() else 1


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
