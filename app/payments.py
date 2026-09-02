"""Интеграция с ЮKassa (прямая работа с API через официальный SDK).

Чек для самозанятого формируется на стороне ЮKassa (привязка к «Мой налог»).
Мы передаём данные позиции чека (receipt). Точный набор полей для НПД
(признак способа/предмета расчёта, vat_code) — уточнить у ЮKassa.
TODO(client): подтвердить параметры чека для самозанятого.
"""
from __future__ import annotations

import uuid

from yookassa import Configuration, Payment as YkPayment
from yookassa.client import ApiClient

from app.config import settings


def _enable_proxy(proxy_url: str) -> None:
    """Заворачивает ТОЛЬКО запросы SDK ЮKassa через указанный прокси.

    SDK на каждый запрос создаёт свою requests.Session в ApiClient.get_session.
    Патчим её, добавляя proxies, — Telegram (aiohttp) это не затрагивает.
    HTTPS идёт туннелем (CONNECT), поэтому прокси не видит ключ и данные платежа.
    """
    proxies = {"http": proxy_url, "https": proxy_url}
    original_get_session = ApiClient.get_session

    def get_session_with_proxy(self):  # noqa: ANN001
        session = original_get_session(self)
        session.proxies.update(proxies)
        return session

    ApiClient.get_session = get_session_with_proxy


def configure() -> None:
    """Настройка SDK. Вызывать один раз при старте."""
    if settings.yookassa_shop_id and settings.yookassa_secret_key:
        Configuration.configure(
            settings.yookassa_shop_id, settings.yookassa_secret_key
        )
    if settings.yookassa_proxy_url:
        _enable_proxy(settings.yookassa_proxy_url)


def _receipt(customer_email: str) -> dict:
    """Данные чека. Для самозанятого (НПД).

    TODO(client)/уточнить у ЮKassa:
      - vat_code: для НПД обычно 1 (без НДС)
      - payment_subject: 'service' (услуга) — при необходимости скорректировать
      - payment_mode: 'full_payment' (полный расчёт)
      - контакт покупателя: нужен email ИЛИ телефон
    """
    return {
        "customer": {"email": customer_email},
        "items": [
            {
                "description": settings.product_title,
                "quantity": "1.00",
                "amount": {"value": f"{settings.price_rub}.00", "currency": "RUB"},
                "vat_code": 1,
                "payment_subject": "service",
                "payment_mode": "full_payment",
            }
        ],
    }


def create_payment(
    telegram_id: int,
    internal_payment_id: int,
    return_url: str,
    customer_email: str | None = None,
) -> dict:
    """Создаёт платёж в ЮKassa. Возвращает {id, status, confirmation_url}."""
    email = customer_email or settings.yookassa_receipt_fallback_email
    idempotence_key = str(uuid.uuid4())

    payment = YkPayment.create(
        {
            "amount": {"value": f"{settings.price_rub}.00", "currency": "RUB"},
            "capture": True,  # одностадийная оплата (списание сразу)
            "confirmation": {"type": "redirect", "return_url": return_url},
            "description": settings.product_title,
            "receipt": _receipt(email),
            "metadata": {
                "telegram_id": str(telegram_id),
                "internal_payment_id": str(internal_payment_id),
            },
        },
        idempotence_key,
    )

    return {
        "id": payment.id,
        "status": payment.status,
        "confirmation_url": payment.confirmation.confirmation_url,
    }


def get_payment_status(yk_id: str) -> str:
    """Возвращает актуальный статус платежа из ЮKassa.

    Синхронный вызов SDK (requests) — вызывать через asyncio.to_thread,
    чтобы не блокировать event loop. Статусы: pending | waiting_for_capture
    | succeeded | canceled.
    """
    payment = YkPayment.find_one(yk_id)
    return payment.status
