"""Периодическая сверка незавершённых платежей за интенсив с ЮKassa.

Зачем. ТЗ обещает участнику: «После оплаты вы получите подтверждение прямо
в этом боте». Обеспечить это должен вебхук payment.succeeded, но он на
стороне клиента может быть не настроен, а разовый опрос после создания
платежа живёт ~15 минут (срок жизни confirmation_url). Человек, оплативший
позже, остался бы без подтверждения.

Эта сверка раз в RECONCILE_EVERY_MIN проходит по «висящим» платежам
интенсива и спрашивает их статус. Запросов немного и они редкие: ЮKassa
агрессивно троттлит частые обращения, поэтому берём не больше BATCH_LIMIT
платежей за проход и делаем паузу между запросами.
"""
from __future__ import annotations

import asyncio
import logging

from app.payments import get_payment_status
from app.repo import (
    list_pending_intensive_payments,
    update_payment_status,
)
from app.runtime import scheduler

log = logging.getLogger(__name__)

RECONCILE_EVERY_MIN = 10
BATCH_LIMIT = 20
PAUSE_BETWEEN_SEC = 1.0


def schedule_reconciliation() -> None:
    """Ставит периодическую сверку. Вызывать один раз при старте."""
    scheduler.add_job(
        reconcile_pending_payments,
        trigger="interval",
        minutes=RECONCILE_EVERY_MIN,
        id="intensive_reconcile",
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=600,
    )
    log.info("Сверка платежей интенсива: раз в %s мин", RECONCILE_EVERY_MIN)


async def reconcile_pending_payments() -> None:
    # Импорт внутри функции: app.access тянет планировщик, а тот — этот модуль.
    from app.access import handle_successful_payment, mark_intensive_payment_failed

    try:
        pending = await list_pending_intensive_payments()
    except Exception:  # noqa: BLE001
        log.exception("Сверка: не удалось прочитать список платежей")
        return

    if not pending:
        return

    log.info("Сверка: проверяем %s платежей интенсива", min(len(pending), BATCH_LIMIT))

    for payment in pending[:BATCH_LIMIT]:
        yk_id = payment.yookassa_payment_id
        try:
            # Синхронный SDK — в поток, чтобы не вставал event loop.
            status = await asyncio.to_thread(get_payment_status, yk_id)
        except Exception:  # noqa: BLE001
            log.warning("Сверка: не удалось получить статус платежа %s", yk_id)
            await asyncio.sleep(PAUSE_BETWEEN_SEC)
            continue

        if status == "succeeded":
            log.info("Сверка: платёж %s оплачен — подтверждаем участие", yk_id)
            await update_payment_status(yk_id, status)
            await handle_successful_payment(payment.user_id, yk_id)
        elif status == "canceled":
            log.info("Сверка: платёж %s отменён", yk_id)
            await update_payment_status(yk_id, status)
            await mark_intensive_payment_failed(payment.user_id)
        elif status != payment.status:
            # pending -> waiting_for_capture и т.п.: просто фиксируем.
            await update_payment_status(yk_id, status)

        await asyncio.sleep(PAUSE_BETWEEN_SEC)
