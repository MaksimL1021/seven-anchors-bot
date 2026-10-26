"""Инициализация БД (SQLAlchemy 2.0 async) и фабрика сессий."""
from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.config import settings


class Base(DeclarativeBase):
    pass


def _ensure_sqlite_dir() -> None:
    """Для SQLite создаём каталог под файл БД, если его ещё нет."""
    url = settings.database_url
    if url.startswith("sqlite") and ":///" in url:
        path = url.split(":///", 1)[1]
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)


_ensure_sqlite_dir()

engine = create_async_engine(settings.database_url, echo=False, future=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


def _add_missing_columns(conn) -> None:  # noqa: ANN001
    """Доводит существующие таблицы до текущей схемы.

    create_all создаёт недостающие ТАБЛИЦЫ, но не добавляет колонки в уже
    существующие. Боевая БД живёт с данными, пересоздавать её нельзя, а
    полноценный Alembic для одной-двух колонок избыточен. Поэтому сверяемся
    с реальной схемой и добиваем недостающее через ALTER TABLE.
    """
    from sqlalchemy import inspect, text

    inspector = inspect(conn)
    existing = {t: {c["name"] for c in inspector.get_columns(t)} for t in inspector.get_table_names()}

    # payments.product — появился вместе с интенсивом «Мне можно».
    if "payments" in existing and "product" not in existing["payments"]:
        conn.execute(
            text("ALTER TABLE payments ADD COLUMN product VARCHAR(32) DEFAULT 'practices'")
        )
        # Всё, что было оплачено до интенсива, — это практики.
        conn.execute(text("UPDATE payments SET product = 'practices' WHERE product IS NULL"))


async def init_db() -> None:
    # Импортируем модели, чтобы они зарегистрировались в metadata.
    from app import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
