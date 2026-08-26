"""Выдача доступа после успешной оплаты (общая точка для вебхука)."""
from __future__ import annotations

import logging

from aiogram.exceptions import TelegramAPIError

from app import keyboards, texts
from app.repo import mark_paid
from app.runtime import get_bot
from app.scheduler import cancel_payment_reminders

log = logging.getLogger(__name__)


async def grant_access(telegram_id: int, yookassa_payment_id: str) -> None:
    """Идемпотентно: помечаем оплату, гасим напоминания, шлём Сообщение №6."""
    # 1) Немедленно снимаем запланированные продающие задачи.
    cancel_payment_reminders(telegram_id)

    # 2) Обновляем БД (paid=true, paid_at, отмена напоминаний в стейте).
    result = await mark_paid(telegram_id, yookassa_payment_id)
    if result is None:
        log.warning("grant_access: пользователь %s не найден", telegram_id)
        return
    _user, newly_paid = result

    # 3) Сообщение №6 шлём только при первой оплате — защита от повторных вебхуков.
    if not newly_paid:
        log.info("grant_access: повторный вебхук для %s, пропускаем Сообщение №6", telegram_id)
        return

    try:
        await get_bot().send_message(
            telegram_id,
            texts.MSG_6_PAID,
            reply_markup=keyboards.kb_open_practices(),
        )
    except TelegramAPIError:
        log.exception("Не удалось отправить Сообщение №6 пользователю %s", telegram_id)
