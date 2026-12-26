"""Alembic environment: connects with DATABASE_URL and uses the application's tables."""

from logging.config import fileConfig

from alembic import context

from app import models  # noqa: F401  Registers every table on Base.metadata.
from app.db import Base, make_engine


config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logging", True):
    fileConfig(config.config_file_name)


def run_migrations_online() -> None:
    # Tests may pass an explicit URL. Normal runs read DATABASE_URL.
    engine = make_engine(config.get_main_option("sqlalchemy.url") or None)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline SQL generation is not supported. Run against a database.")
run_migrations_online()
