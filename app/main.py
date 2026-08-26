"""Точка входа: бот (long-polling) + FastAPI (вебхук/Mini App) в одном loop."""
from __future__ import annotations

import asyncio
import logging

import uvicorn

from app.bot import build_bot, build_dispatcher
from app.config import settings
from app.db import init_db
from app.payments import configure as configure_yookassa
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
            dp.start_polling(bot),
            server.serve(),
        )
    finally:
        scheduler.shutdown(wait=False)
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
