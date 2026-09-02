"""Фоновый опрос статуса платежа ЮKassa — подстраховка на случай, если

вебхук `payment.succeeded` не настроен/не дошёл. После создания платежа
раз в POLL_INTERVAL_SEC спрашиваем у ЮKassa его статус и при `succeeded`
выдаём доступ (grant_access идемпотентен, поэтому дубля с вебхуком нет).

Опрос щадящий: один запрос в интервал и ТОЛЬКО пока платёж «висит»; при
оплате/отмене/таймауте прекращаем. Блокирующий SDK-вызов уходит в поток,
event loop не встаёт.
"""
from __future__ import annotations

import asyncio
import logging

from app.access import grant_access
from app.payments import get_payment_status
from app.repo import get_user

log = logging.getLogger(__name__)

POLL_INTERVAL_SEC = 10
POLL_MAX_ATTEMPTS = 90  # ~15 минут — столько живёт confirmation_url у ЮKassa

# Держим ссылки на фоновые задачи, чтобы их не собрал GC (fire-and-forget).
_tasks: set[asyncio.Task] = set()


def start_payment_poll(yk_id: str, telegram_id: int) -> None:
    """Запускает фоновый опрос платежа (без ожидания)."""
    task = asyncio.create_task(_poll(yk_id, telegram_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _poll(yk_id: str, telegram_id: int) -> None:
    for _ in range(POLL_MAX_ATTEMPTS):
        await asyncio.sleep(POLL_INTERVAL_SEC)

        # Уже оплачено (напр. вебхук успел раньше) — опрос больше не нужен.
        user = await get_user(telegram_id)
        if user is not None and user.paid:
            return

        try:
            status = await asyncio.to_thread(get_payment_status, yk_id)
        except Exception:  # noqa: BLE001
            log.exception("poll: не удалось получить статус платежа %s", yk_id)
            continue

        if status == "succeeded":
            log.info("poll: платёж %s succeeded — выдаём доступ %s", yk_id, telegram_id)
            await grant_access(telegram_id, yk_id)
            return
        if status == "canceled":
            log.info("poll: платёж %s canceled — прекращаем опрос", yk_id)
            return

    log.info("poll: таймаут опроса платежа %s (доступ не выдан)", yk_id)
