"""Точка входа: бот (long-polling) + FastAPI (вебхук/Mini App) в одном loop."""
from __future__ import annotations

import asyncio
import logging

import uvicorn

from app.bot import build_bot, build_dispatcher
from app.config import settings
from app.db import init_db
from app.payments import configure as configure_yookassa
from app.reconcile import schedule_reconciliation
from app.runtime import scheduler, set_bot
from app.webapp import create_app

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("app")


async def main() -> None:
    await init_db()
    configure_yookassa()

    bot = build_bot()
    dp = build_dispatcher()
    set_bot(bot)

    scheduler.start()
    log.info("Scheduler started")

    # Страховка на случай ненастроенного вебхука ЮKassa (см. app/reconcile.py).
    schedule_reconciliation()

    web_app = create_app()
    config = uvicorn.Config(
        web_app,
        host=settings.host,
        port=settings.port,
        loop="asyncio",
        log_level="info",
    )
    server = uvicorn.Server(config)

    log.info("Starting bot polling + HTTP server on %s:%s", settings.host, settings.port)
    try:
        await asyncio.gather(
            _run_polling_forever(dp, bot),
            server.serve(),
        )
    finally:
        scheduler.shutdown(wait=False)
        await bot.session.close()


async def _run_polling_forever(dp, bot) -> None:
    """Устойчивый long-polling.

    Сетевые сбои Telegram (обрыв соединения, таймаут, временный блок egress)
    НЕ должны ронять весь процесс — иначе вместе с ботом ложится и HTTP-сервер
    с вебхуком ЮKassa. Поэтому ловим исключения и перезапускаем polling с
    нарастающей паузой (backoff), а не выходим из main().
    """
    backoff = 1
    while True:
        try:
            await dp.start_polling(bot, handle_signals=False)
            return  # штатное завершение (напр. по остановке dispatcher)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Polling упал, перезапуск через %s с", backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
