"""Конфигурация из переменных окружения (.env)."""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Telegram
    bot_token: str = Field(default="", alias="BOT_TOKEN")
    bot_username: str = Field(default="", alias="BOT_USERNAME")
    # Прокси ТОЛЬКО для трафика к api.telegram.org (напр. когда сервер в РФ,
    # а провайдер блокирует подсети Telegram 149.154.0.0/16, 91.108.0.0/16).
    # Формат: socks5://user:pass@host:port или http://user:pass@host:port.
    # Пусто — идём напрямую.
    telegram_proxy_url: str = Field(default="", alias="TELEGRAM_PROXY_URL")

    # Публичные адреса
    public_base_url: str = Field(default="https://example.com", alias="PUBLIC_BASE_URL")
    webapp_url: str = Field(default="https://example.com/webapp/", alias="WEBAPP_URL")

    # HTTP
    host: str = Field(default="0.0.0.0", alias="HOST")
    port: int = Field(default=8080, alias="PORT")

    # БД
    database_url: str = Field(
        default="sqlite+aiosqlite:///./data/app.db", alias="DATABASE_URL"
    )

    # ЮKassa
    yookassa_shop_id: str = Field(default="", alias="YOOKASSA_SHOP_ID")
    yookassa_secret_key: str = Field(default="", alias="YOOKASSA_SECRET_KEY")
    yookassa_receipt_fallback_email: str = Field(
        default="receipts@example.com", alias="YOOKASSA_RECEIPT_FALLBACK_EMAIL"
    )
    # Прокси ТОЛЬКО для трафика к api.yookassa.ru (напр. когда сервер вне РФ,
    # а ЮKassa не пускает зарубежные IP). Формат: http://user:pass@host:port
    # или socks5://user:pass@host:port. Пусто — идём напрямую.
    yookassa_proxy_url: str = Field(default="", alias="YOOKASSA_PROXY_URL")

    # Бизнес-параметры
    price_rub: int = Field(default=600, alias="PRICE_RUB")
    product_title: str = Field(default="Стоп-тревога", alias="PRODUCT_TITLE")
    unlock_interval_hours: int = Field(default=12, alias="UNLOCK_INTERVAL_HOURS")
    # Тест-режим: если > 0, интервал считается в минутах (перебивает часы).
    unlock_interval_minutes: float = Field(default=0, alias="UNLOCK_INTERVAL_MINUTES")
    reminder_1_after_min: int = Field(default=15, alias="REMINDER_1_AFTER_MIN")
    reminder_2_after_min: int = Field(default=60, alias="REMINDER_2_AFTER_MIN")

    # Заглушка оплаты: кнопка «Оплатить» сразу выдаёт доступ (для тестов Mini App).
    payments_stub: bool = Field(default=False, alias="PAYMENTS_STUB")

    # Внешние ссылки
    link_talk: str = Field(default="https://t.me/", alias="LINK_TALK")
    link_demo: str = Field(default="https://t.me/", alias="LINK_DEMO")
    # Кнопки главного меню (Сообщение №1).
    link_consult: str = Field(
        default="https://forms.yandex.ru/u/6a82364c902902dd90d5cfb8",
        alias="LINK_CONSULT",
    )
    link_channels: str = Field(
        default="https://irinayakut.taplink.ws", alias="LINK_CHANNELS"
    )

    @property
    def webhook_path(self) -> str:
        return "/yookassa/webhook"

    @property
    def price_kopecks(self) -> int:
        return self.price_rub * 100

    @property
    def payments_are_stubbed(self) -> bool:
        """Заглушка активна явно или когда ключи ЮKassa не заданы."""
        return self.payments_stub or not (
            self.yookassa_shop_id and self.yookassa_secret_key
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
