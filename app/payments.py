"""Интеграция с ЮKassa (прямая работа с API через официальный SDK).

Чек для самозанятого формируется на стороне ЮKassa (привязка к «Мой налог»).
Мы передаём данные позиции чека (receipt). Точный набор полей для НПД
(признак способа/предмета расчёта, vat_code) — уточнить у ЮKassa.
TODO(client): подтвердить параметры чека для самозанятого.
"""
from __future__ import annotations

import logging
import time
import uuid

from yookassa import Configuration, Payment as YkPayment
from yookassa.client import ApiClient
from yookassa.domain.exceptions import (
    BadRequestError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)

from app.config import settings

log = logging.getLogger(__name__)

# Таймаут одного HTTP-запроса к ЮKassa: (connect, read) в секундах. SDK вызывает
# session.request БЕЗ timeout — без этого зависший коннект (напр. флап на
# ЮKassa-мосте для сервера вне РФ) висит фактически бесконечно, и «Оплатить»
# замирает. С таймаутом запрос падает быстро, и ретрай пережёвывает сбой.
_YK_TIMEOUT = (5, 10)

# Сколько раз повторяем создание платежа при транзиентном сбое. Повтор идёт с
# ТЕМ ЖЕ idempotence-ключом — ЮKassa дедуплицирует, дубля платежа не будет.
_CREATE_MAX_ATTEMPTS = 3

# Ошибки самого запроса — повторять бессмысленно (не «вылечатся»).
_NON_RETRYABLE = (BadRequestError, ForbiddenError, NotFoundError, UnauthorizedError)


def _patch_session(proxy_url: str | None) -> None:
    """Патчит сессию SDK ЮKassa: (1) таймаут на каждый запрос, (2) прокси.

    SDK на каждый запрос создаёт свою requests.Session в ApiClient.get_session
    и вызывает session.request без timeout. Оборачиваем request, подставляя
    таймаут по умолчанию, и при необходимости добавляем proxies — только для
    ЮKassa (Telegram/aiohttp это не затрагивает). HTTPS идёт туннелем (CONNECT),
    поэтому прокси не видит ключ и данные платежа.
    """
    proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None
    original_get_session = ApiClient.get_session

    def get_session_patched(self):  # noqa: ANN001
        session = original_get_session(self)
        if proxies:
            session.proxies.update(proxies)
        original_request = session.request

        def request_with_timeout(*args, **kwargs):
            kwargs.setdefault("timeout", _YK_TIMEOUT)
            return original_request(*args, **kwargs)

        session.request = request_with_timeout
        return session

    ApiClient.get_session = get_session_patched


def configure() -> None:
    """Настройка SDK. Вызывать один раз при старте."""
    if settings.yookassa_shop_id and settings.yookassa_secret_key:
        # max_attempts=0 — отключаем внутренний ретрай SDK (urllib3): его backoff
        # стекуется с нашим ретраем и с таймаутом, раздувая задержку до десятков
        # секунд при флапе. Оставляем один чистый ретрай — в create_payment.
        Configuration.configure(
            settings.yookassa_shop_id,
            settings.yookassa_secret_key,
            timeout=10,
            max_attempts=0,
        )
    # Патчим сессию всегда (таймаут обязателен), прокси добавляем, если задан.
    _patch_session(settings.yookassa_proxy_url or None)


def _receipt(customer_email: str, amount_rub: int, description: str) -> dict:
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
                "description": description,
                "quantity": "1.00",
                "amount": {"value": f"{amount_rub}.00", "currency": "RUB"},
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
    amount_rub: int | None = None,
    description: str | None = None,
) -> dict:
    """Создаёт платёж в ЮKassa. Возвращает {id, status, confirmation_url}.

    amount_rub/description не заданы — берём параметры основного продукта
    (7 практик). Интенсив «Мне можно» передаёт свою цену и своё название,
    они же уходят в чек.

    Транзиентные сетевые сбои (таймаут/обрыв на мосте) повторяем до
    _CREATE_MAX_ATTEMPTS раз с одним idempotence-ключом — ЮKassa дедуплицирует,
    задвоения платежа не будет. Ошибки самого запроса (400/401/403/404) не
    повторяем.
    """
    email = customer_email or settings.yookassa_receipt_fallback_email
    amount = amount_rub if amount_rub is not None else settings.price_rub
    title = description or settings.product_title
    idempotence_key = str(uuid.uuid4())
    payload = {
        "amount": {"value": f"{amount}.00", "currency": "RUB"},
        "capture": True,  # одностадийная оплата (списание сразу)
        "confirmation": {"type": "redirect", "return_url": return_url},
        "description": title,
        "receipt": _receipt(email, amount, title),
        "metadata": {
            "telegram_id": str(telegram_id),
            "internal_payment_id": str(internal_payment_id),
        },
    }

    last_exc: Exception | None = None
    for attempt in range(1, _CREATE_MAX_ATTEMPTS + 1):
        try:
            payment = YkPayment.create(payload, idempotence_key)
            return {
                "id": payment.id,
                "status": payment.status,
                "confirmation_url": payment.confirmation.confirmation_url,
            }
        except _NON_RETRYABLE:
            raise
        except Exception as exc:  # noqa: BLE001 — сеть/таймаут/5xx/429
            last_exc = exc
            log.warning(
                "create_payment: попытка %d/%d не удалась: %r",
                attempt, _CREATE_MAX_ATTEMPTS, exc,
            )
            if attempt < _CREATE_MAX_ATTEMPTS:
                time.sleep(0.5 * attempt)

    assert last_exc is not None
    raise last_exc


def get_payment_status(yk_id: str) -> str:
    """Возвращает актуальный статус платежа из ЮKassa.

    Синхронный вызов SDK (requests) — вызывать через asyncio.to_thread,
    чтобы не блокировать event loop. Статусы: pending | waiting_for_capture
    | succeeded | canceled.
    """
    payment = YkPayment.find_one(yk_id)
    return payment.status
