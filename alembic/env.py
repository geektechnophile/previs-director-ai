import os
from logging.config import fileConfig
from alembic import context
from sqlalchemy import engine_from_config, pool
from previs.config.settings import settings
try:
    from previs.db.session_and_models import Base
except Exception:  # optional Postgres profile not installed/configured
    Base = None

config = context.config

resolved_sync_url = (
    os.environ.get("SYNC_DATABASE_URL")
    or settings.sync_database_url
    or settings.database_url.replace("+asyncpg", "+psycopg")
)
config.set_main_option("sqlalchemy.url", resolved_sync_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata if Base is not None else None


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()