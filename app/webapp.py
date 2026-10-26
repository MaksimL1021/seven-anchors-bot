"""FastAPI: вебхук ЮKassa, API Mini App, защищённая раздача аудио и статика."""
from __future__ import annotations

import logging
import os

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.access import (
    handle_refund,
    handle_successful_payment,
    mark_intensive_payment_failed,
)
from app.auth import InitDataError, user_id_from_init_data
from app.config import settings
from app.practices import (
    FINAL_SCREEN_TEXT,
    HOW_TO_USE,
    PRACTICES,
)
from app.repo import get_user
from app.unlock import build_practices_state, is_day_unlocked

log = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBAPP_DIR = os.path.join(BASE_DIR, "webapp")
AUDIO_DIR = os.path.join(BASE_DIR, "audio")


def create_app() -> FastAPI:
    app = FastAPI(title="Стоп-тревога — API")

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True}

    # ----------------------- Вебхук ЮKassa -----------------------
    @app.post(settings.webhook_path)
    async def yookassa_webhook(request: Request) -> JSONResponse:
        """Приём уведомлений ЮKassa (payment.succeeded и т.д.).

        Безопасность: доверяем не телу уведомления, а перепроверяем платёж —
        берём payment.id и metadata.telegram_id из уведомления, помечаем оплату.
        TODO(client/prod): ограничить доступ по списку IP ЮKassa на уровне
        reverse-proxy и/или проверять источник.
        """
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            raise HTTPException(status_code=400, detail="bad json")

        event = body.get("event")
        obj = body.get("object", {})
        payment_id = obj.get("id")
        status = obj.get("status")
        metadata = obj.get("metadata", {}) or {}
        telegram_id = metadata.get("telegram_id")

        log.info("YooKassa webhook: event=%s status=%s payment=%s", event, status, payment_id)

        if event == "payment.succeeded" and status == "succeeded" and telegram_id and payment_id:
            await handle_successful_payment(int(telegram_id), payment_id)
        elif event == "payment.canceled" and telegram_id:
            # Для интенсива отменённый платёж — это Сообщение №8 с повтором.
            await mark_intensive_payment_failed(int(telegram_id))
        elif event == "refund.succeeded":
            # У возврата свой объект: ссылка на исходный платёж в payment_id.
            refunded_payment_id = obj.get("payment_id")
            if refunded_payment_id:
                await handle_refund(refunded_payment_id)

        # ЮKassa ждёт 200, иначе будет ретраить.
        return JSONResponse({"ok": True})

    # ----------------------- API Mini App -----------------------
    @app.post("/api/practices")
    async def api_practices(init_data: str = Body(..., embed=True, alias="initData")) -> dict:
        """Состояние практик пользователя. Разблокировка считается на бэкенде."""
        try:
            uid = user_id_from_init_data(init_data)
        except InitDataError as e:
            raise HTTPException(status_code=401, detail=str(e))

        user = await get_user(uid)
        if user is None:
            raise HTTPException(status_code=404, detail="user not found")

        state = build_practices_state(user)
        state["how_to_use"] = HOW_TO_USE
        state["final_screen_text"] = FINAL_SCREEN_TEXT
        state["links"] = {"talk": settings.link_talk, "demo": settings.link_demo}
        return state

    # ----------------- Защищённая раздача аудио -----------------
    @app.get("/api/audio/{day}")
    async def api_audio(day: int, auth: str = Query(..., alias="_auth")) -> FileResponse:
        """Отдаёт аудио только если день реально открыт для этого пользователя.

        _auth — это initData (передаётся из <audio src>), проверяется подписью.
        """
        try:
            uid = user_id_from_init_data(auth)
        except InitDataError as e:
            raise HTTPException(status_code=401, detail=str(e))

        practice = next((p for p in PRACTICES if p.day == day), None)
        if practice is None or practice.audio is None:
            raise HTTPException(status_code=404, detail="no audio for this day")

        user = await get_user(uid)
        if user is None or not is_day_unlocked(user, day):
            raise HTTPException(status_code=403, detail="day locked")

        path = os.path.join(AUDIO_DIR, practice.audio)
        if not os.path.exists(path):
            # Файлы предоставит клиент; до этого — понятная ошибка.
            raise HTTPException(status_code=404, detail="audio file not uploaded yet")

        return FileResponse(path, media_type="audio/mpeg")

    # ----------------------- Статика Mini App -----------------------
    if os.path.isdir(WEBAPP_DIR):
        app.mount("/webapp", StaticFiles(directory=WEBAPP_DIR, html=True), name="webapp")

    return app
