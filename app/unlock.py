"""Логика разблокировки практик — ЕДИНСТВЕННЫЙ источник правды (бэкенд).

Правило из ТЗ: день N доступен при now >= paid_at + (N-1) * interval.
День 1 открыт сразу после оплаты. Проверять на бэкенде, чтобы нельзя было
открыть практику через код страницы Mini App.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.config import settings
from app.models import User
from app.practices import PRACTICES, TOTAL_DAYS


def _interval() -> timedelta:
    # Тест-режим: минуты перебивают часы, если заданы.
    if settings.unlock_interval_minutes and settings.unlock_interval_minutes > 0:
        return timedelta(minutes=settings.unlock_interval_minutes)
    return timedelta(hours=settings.unlock_interval_hours)


def _as_utc(dt: datetime) -> datetime:
    """SQLite отдаёт naive datetime — считаем такие значения в UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def unlock_time_for_day(paid_at: datetime, day: int) -> datetime:
    """Момент, когда становится доступен `day` (1..7)."""
    return _as_utc(paid_at) + _interval() * (day - 1)


def is_day_unlocked(user: User, day: int, now: datetime | None = None) -> bool:
    if not user.paid or user.paid_at is None:
        return False
    now = now or datetime.now(timezone.utc)
    return now >= unlock_time_for_day(user.paid_at, day)


def current_open_day(user: User, now: datetime | None = None) -> int:
    """Крайний открытый день (0, если ещё ничего не открыто)."""
    if not user.paid or user.paid_at is None:
        return 0
    now = now or datetime.now(timezone.utc)
    open_day = 0
    for p in PRACTICES:
        if now >= unlock_time_for_day(user.paid_at, p.day):
            open_day = p.day
        else:
            break
    return open_day


def next_unlock_at(user: User, now: datetime | None = None) -> datetime | None:
    """Когда откроется следующая закрытая практика (None, если все открыты)."""
    if not user.paid or user.paid_at is None:
        return None
    now = now or datetime.now(timezone.utc)
    for p in PRACTICES:
        t = unlock_time_for_day(user.paid_at, p.day)
        if now < t:
            return t
    return None


def build_practices_state(user: User, now: datetime | None = None) -> dict:
    """Состояние для Mini App. Заблокированные дни не раскрывают контент/аудио."""
    now = now or datetime.now(timezone.utc)
    days = []
    for p in PRACTICES:
        unlocked = is_day_unlocked(user, p.day, now)
        unlock_at = unlock_time_for_day(user.paid_at, p.day) if user.paid_at else None
        item = {
            "day": p.day,
            "title": p.title,
            "unlocked": unlocked,
            "unlock_at": unlock_at.isoformat() if unlock_at else None,
            "has_talk_button": p.has_talk_button,
            "has_audio": p.audio is not None,
        }
        if unlocked:
            # Контент отдаём ТОЛЬКО для открытых дней.
            item["intro"] = p.intro
            item["how_to"] = p.how_to
            item["task"] = p.task
            item["talk_text"] = p.talk_text
            item["outro"] = p.outro
            # URL защищённого эндпоинта раздачи аудио (по номеру дня).
            item["audio_url"] = f"/audio/{p.day}" if p.audio else None
        days.append(item)

    open_day = current_open_day(user, now)
    nxt = next_unlock_at(user, now)
    return {
        "paid": user.paid,
        "paid_at": user.paid_at.isoformat() if user.paid_at else None,
        "interval_hours": settings.unlock_interval_hours,
        "total_days": TOTAL_DAYS,
        "current_open_day": open_day,
        "all_unlocked": open_day >= TOTAL_DAYS,
        "next_unlock_at": nxt.isoformat() if nxt else None,
        "days": days,
    }
