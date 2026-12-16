"""Alembic 环境配置。

数据库路径来自应用配置（H3MAKER_DATA_DIR），与运行时保持同一来源。
SQLite 迁移时同样启用外键约束。
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, event

from app.config import get_settings
from app.domain import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
settings.db_path.parent.mkdir(parents=True, exist_ok=True)
config.set_main_option("sqlalchemy.url", f"sqlite:///{settings.db_path}")

target_metadata = Base.metadata


def _run_migrations(offline: bool) -> None:
    url = config.get_main_option("sqlalchemy.url")
    connect_args = {"check_same_thread": False}
    engine = create_engine(url, connect_args=connect_args)

    if not offline:

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,  # SQLite  Alter table 支持有限，批处理模式迁移
        )
        with context.begin_transaction():
            context.run_migrations()


def run_migrations_offline() -> None:
    _run_migrations(offline=True)


def run_migrations_online() -> None:
    _run_migrations(offline=False)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
