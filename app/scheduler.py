"""Планировщик продающих напоминаний (Сообщения №4 и №5).

Тайминг от момента показа экрана оплаты:
  +15 мин -> Сообщение №4 (если не оплачено)
  +60 мин -> Сообщение №5 (если не оплачено)

Отмена: после успешной оплаты немедленно снимаем запланированные задачи
этого пользователя. Дополнительно каждая задача перед отправкой ещё раз
проверяет в БД, что оплаты нет и напоминания не отменены — гарантия того,
что после оплаты продающие сообщения не уйдут даже при гонке.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.jobstores.base import JobLookupError

from app import intensive_texts as it
from app import keyboards, texts
from app.config import settings
from app.repo import (
    get_registration,
    get_reminder_state,
    get_user,
    mark_reminder_sent,
    update_registration,
)
from app.runtime import get_bot, scheduler

log = logging.getLogger(__name__)


def _job_id(which: int, telegram_id: int) -> str:
    return f"reminder{which}_{telegram_id}"


def schedule_payment_reminders(telegram_id: int) -> None:
    """Ставит/перепланирует оба напоминания от текущего момента."""
    now = datetime.now(timezone.utc)

    scheduler.add_job(
        _send_reminder,
        trigger="date",
        run_date=now + timedelta(minutes=settings.reminder_1_after_min),
        args=[telegram_id, 1],
        id=_job_id(1, telegram_id),
        replace_existing=True,
        misfire_grace_time=3600,
    )
    scheduler.add_job(
        _send_reminder,
        trigger="date",
        run_date=now + timedelta(minutes=settings.reminder_2_after_min),
        args=[telegram_id, 2],
        id=_job_id(2, telegram_id),
        replace_existing=True,
        misfire_grace_time=3600,
    )


def cancel_payment_reminders(telegram_id: int) -> None:
    """Снимает обе задачи. Вызывать сразу после успешной оплаты."""
    for which in (1, 2):
        try:
            scheduler.remove_job(_job_id(which, telegram_id))
        except JobLookupError:
            pass


async def _send_reminder(telegram_id: int, which: int) -> None:
    # Страховка от гонки: перечитываем состояние прямо перед отправкой.
    user = await get_user(telegram_id)
    if user is None or user.paid:
        return
    rs = await get_reminder_state(telegram_id)
    if rs is None or rs.canceled:
        return
    if which == 1 and rs.reminder1_sent:
        return
    if which == 2 and rs.reminder2_sent:
        return

    bot = get_bot()
    if which == 1:
        text, kb = texts.MSG_4_REMINDER_1, keyboards.kb_reminder_1()
    else:
        text, kb = texts.MSG_5_REMINDER_2, keyboards.kb_reminder_2()

    try:
        await bot.send_message(telegram_id, text, reply_markup=kb)
        await mark_reminder_sent(telegram_id, which)
    except Exception:  # noqa: BLE001
        log.exception("Не удалось отправить напоминание %s пользователю %s", which, telegram_id)


# --------------------- Интенсив «Мне можно» ---------------------

def _intensive_job_id(telegram_id: int) -> str:
    return f"intensive_reminder_{telegram_id}"


def schedule_intensive_reminder(telegram_id: int) -> None:
    """Одно напоминание через 24 ч тем, кто зарегистрировался, но не оплатил."""
    run_at = datetime.now(timezone.utc) + timedelta(
        hours=settings.intensive_reminder_after_hours
    )
    scheduler.add_job(
        _send_intensive_reminder,
        trigger="date",
        run_date=run_at,
        args=[telegram_id],
        id=_intensive_job_id(telegram_id),
        replace_existing=True,
        misfire_grace_time=3600,
    )


def cancel_intensive_reminder(telegram_id: int) -> None:
    try:
        scheduler.remove_job(_intensive_job_id(telegram_id))
    except JobLookupError:
        pass


async def _send_intensive_reminder(telegram_id: int) -> None:
    # Перечитываем анкету перед отправкой: за сутки человек мог оплатить
    # или отписаться от напоминаний.
    reg = await get_registration(telegram_id)
    if reg is None or reg.status == "paid":
        return
    if reg.reminder_opted_out or reg.reminder_sent:
        return

    try:
        await get_bot().send_message(
            telegram_id,
            it.msg_9_reminder(reg.name or "Здравствуйте"),
            reply_markup=keyboards.kb_intensive_reminder(),
        )
        await update_registration(telegram_id, reminder_sent=True)
    except Exception:  # noqa: BLE001
        log.exception("Не удалось отправить напоминание об интенсиве %s", telegram_id)
