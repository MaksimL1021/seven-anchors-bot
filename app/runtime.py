"""Глобальные синглтоны, доступные из бота, планировщика и веб-хука."""
from __future__ import annotations

from apscheduler.schedulers.asyncio import AsyncIOScheduler

# Планировщик отложенных напоминаний (jobs с id = reminderN_<user_id>).
scheduler = AsyncIOScheduler(timezone="UTC")

# Экземпляр бота выставляется в main.py при старте (нужен планировщику/вебхуку).
_bot = None


def set_bot(bot) -> None:
    global _bot
    _bot = bot


def get_bot():
    if _bot is None:
        raise RuntimeError("Bot не инициализирован. Вызовите set_bot() в main.py.")
    return _bot
