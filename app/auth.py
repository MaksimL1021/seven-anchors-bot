"""Проверка подлинности Telegram WebApp initData (защита Mini App API).

Алгоритм: https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
secret_key = HMAC_SHA256(key="WebAppData", msg=bot_token)
hash       = HMAC_SHA256(key=secret_key, msg=data_check_string)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from app.config import settings

# Максимальный «возраст» initData (защита от переигрывания), сек.
MAX_AUTH_AGE = 24 * 3600


class InitDataError(Exception):
    pass


def validate_init_data(init_data: str) -> dict:
    """Проверяет подпись initData и возвращает распарсенные поля (включая user).

    Бросает InitDataError при любой невалидности.
    """
    if not init_data:
        raise InitDataError("empty initData")

    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        raise InitDataError("no hash")

    data_check_string = "\n".join(
        f"{k}={pairs[k]}" for k in sorted(pairs.keys())
    )
    secret_key = hmac.new(
        b"WebAppData", settings.bot_token.encode(), hashlib.sha256
    ).digest()
    calc_hash = hmac.new(
        secret_key, data_check_string.encode(), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(calc_hash, received_hash):
        raise InitDataError("bad hash")

    auth_date = int(pairs.get("auth_date", "0"))
    if auth_date and (time.time() - auth_date) > MAX_AUTH_AGE:
        raise InitDataError("initData expired")

    if "user" in pairs:
        try:
            pairs["user"] = json.loads(pairs["user"])
        except json.JSONDecodeError as e:
            raise InitDataError("bad user json") from e

    return pairs


def user_id_from_init_data(init_data: str) -> int:
    data = validate_init_data(init_data)
    user = data.get("user")
    if not user or "id" not in user:
        raise InitDataError("no user id")
    return int(user["id"])
