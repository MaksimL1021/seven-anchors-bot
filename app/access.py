"""Выдача доступа после успешной оплаты (общая точка для вебхука)."""
from __future__ import annotations

import logging

from aiogram.exceptions import TelegramAPIError

from app import intensive_texts as it
from app import keyboards, texts
from app.config import settings
from app.repo import (
    get_payment_by_yookassa_id,
    mark_intensive_refunded,
    get_registration,
    mark_intensive_paid,
    mark_paid,
    update_registration,
)
from app.runtime import get_bot
from app.scheduler import cancel_intensive_reminder, cancel_payment_reminders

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


async def handle_successful_payment(telegram_id: int, yookassa_payment_id: str) -> None:
    """Единая точка входа для вебхука и фонового опроса.

    Платежей теперь два вида, поэтому сначала смотрим, за что заплатили:
    по строке платежа определяем продукт и зовём нужную выдачу. Если строку
    не нашли (напр. платёж создан до появления поля product) — считаем, что
    это практики, прежнее поведение.
    """
    payment = await get_payment_by_yookassa_id(yookassa_payment_id)
    product = payment.product if payment else "practices"

    if product == "intensive":
        await grant_intensive(telegram_id, yookassa_payment_id)
    else:
        await grant_access(telegram_id, yookassa_payment_id)


async def grant_intensive(telegram_id: int, yookassa_payment_id: str) -> None:
    """Идемпотентно подтверждает участие в интенсиве (Сообщение №7)."""
    cancel_intensive_reminder(telegram_id)

    result = await mark_intensive_paid(telegram_id, yookassa_payment_id)
    if result is None:
        log.warning("grant_intensive: анкета %s не найдена", telegram_id)
        return
    reg, newly_paid = result

    # Защита от повторного вебхука/опроса: сообщение и уведомление — один раз.
    if not newly_paid:
        log.info("grant_intensive: повторное подтверждение для %s, пропускаем", telegram_id)
        return

    name = reg.name or "Здравствуйте"
    try:
        await get_bot().send_message(
            telegram_id,
            it.msg_7_paid(name),
            reply_markup=keyboards.kb_intensive_paid(),
        )
    except TelegramAPIError:
        log.exception("Не удалось отправить Сообщение №7 пользователю %s", telegram_id)

    await notify_admin_paid(reg)


async def mark_intensive_payment_failed(telegram_id: int) -> None:
    """Оплата прервана/отменена — Сообщение №8 с возможностью повторить."""
    reg = await get_registration(telegram_id)
    if reg is None or reg.status == "paid":
        return
    await update_registration(telegram_id, status="payment_failed")
    try:
        await get_bot().send_message(
            telegram_id,
            it.MSG_8_PAYMENT_FAILED,
            reply_markup=keyboards.kb_intensive_failed(),
        )
    except TelegramAPIError:
        log.exception("Не удалось отправить Сообщение №8 пользователю %s", telegram_id)


async def notify_admin_paid(reg) -> None:  # noqa: ANN001
    """Уведомление администратору о новом оплаченном участнике (п.11 ТЗ)."""
    admins = settings.admin_ids
    if not admins:
        log.warning(
            "ADMIN_CHAT_ID не задан — уведомление об оплате интенсива (%s) не отправлено",
            reg.telegram_id,
        )
        return

    when = reg.paid_at.strftime("%d.%m.%Y %H:%M") if reg.paid_at else ""
    text = it.msg_admin_paid(
        name=reg.name or "—",
        username=reg.username,
        telegram_id=reg.telegram_id,
        amount=reg.amount,
        when=when,
    )
    bot = get_bot()
    for admin_id in admins:
        try:
            await bot.send_message(admin_id, text)
        except TelegramAPIError:
            log.exception("Не удалось уведомить администратора %s", admin_id)


async def handle_refund(yookassa_payment_id: str) -> None:
    """Возврат платежа за интенсив (статус «Возврат», п.10 ТЗ).

    Место участника освобождается, администратор получает уведомление.
    Сообщение участнику не шлём: возврат инициирует человек, и формулировку
    лучше оставить живому разговору, а не авто-тексту.
    """
    telegram_id = await mark_intensive_refunded(yookassa_payment_id)
    if telegram_id is None:
        log.info("handle_refund: анкета по платежу %s не найдена", yookassa_payment_id)
        return

    log.info("handle_refund: возврат по платежу %s, участник %s", yookassa_payment_id, telegram_id)
    bot = get_bot()
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(
                admin_id,
                "Возврат по интенсиву «Мне можно»\n\n"
                f"Telegram ID: {telegram_id}\n"
                f"Платёж: {yookassa_payment_id}\n"
                "Статус: ↩️ Возврат",
            )
        except TelegramAPIError:
            log.exception("Не удалось уведомить администратора %s о возврате", admin_id)
