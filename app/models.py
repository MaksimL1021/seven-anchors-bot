"""Сущности БД: user, payment, reminder_state."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # Метка источника из deep-link (?start=source_vk и т.д.), либо "direct".
    source: Mapped[str] = mapped_column(String(64), default="direct")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    paid: Mapped[bool] = mapped_column(Boolean, default=False)
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # 0 — не начал; 1..7 — крайний доступный «день» практики.
    current_day: Mapped[int] = mapped_column(Integer, default=0)
    # Момент, когда откроется следующая практика (для подсказки/таймера).
    next_unlock_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    payments: Mapped[list["Payment"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    reminder_state: Mapped["ReminderState"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.telegram_id", ondelete="CASCADE")
    )
    amount: Mapped[int] = mapped_column(Integer)  # в рублях
    # created | pending | waiting_for_capture | succeeded | canceled
    status: Mapped[str] = mapped_column(String(32), default="created")
    yookassa_payment_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    user: Mapped["User"] = relationship(back_populates="payments")


class ReminderState(Base):
    """Стейт продающих напоминаний — чтобы не дублировать и корректно гасить."""

    __tablename__ = "reminder_states"

    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.telegram_id", ondelete="CASCADE"),
        primary_key=True,
    )
    # Момент показа экрана оплаты (Сообщение №3) — точка отсчёта напоминаний.
    payment_screen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reminder1_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    reminder2_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    # Отменены ли напоминания (например, после успешной оплаты).
    canceled: Mapped[bool] = mapped_column(Boolean, default=False)

    user: Mapped["User"] = relationship(back_populates="reminder_state")
