"""Бот: deep-link источники + воронка сообщений №1–№3, обработка оплаты."""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app import intensive, intensive_texts as it, keyboards, texts
from app.access import grant_access
from app.config import settings
from app.payments import create_payment
from app.payment_poller import start_payment_poll
from app.repo import (
    create_payment_row,
    attach_yookassa_id,
    get_or_create_user,
    mark_payment_screen_shown,
)
from app.scheduler import schedule_payment_reminders

log = logging.getLogger(__name__)

dp = Dispatcher()

# Разрешённые метки источников из ТЗ.
KNOWN_SOURCES = {"source_vk", "source_tg", "source_inst", "source_tiktok", "source_dzen"}

# Пэйлоад deep-link, открывающего сразу ветку интенсива:
# https://t.me/<bot>?start=intensive
INTENSIVE_PAYLOAD = "intensive"


def _parse_source(command: CommandObject) -> str:
    arg = (command.args or "").strip()
    # Переходы по ссылке на интенсив помечаем отдельно — иначе весь трафик
    # сливается в «direct» и непонятно, что сработало.
    if arg == INTENSIVE_PAYLOAD:
        return "link_intensive"
    return arg if arg in KNOWN_SOURCES else "direct"


@dp.message(CommandStart())
async def on_start(message: Message, command: CommandObject, state: FSMContext) -> None:
    # /start прерывает незаконченную анкету интенсива — иначе следующее
    # сообщение пользователя уйдёт в ввод имени.
    await state.clear()
    source = _parse_source(command)
    # source фиксируется при первом /start (repo не перетирает существующий).
    user = await get_or_create_user(message.from_user.id, source=source)
    log.info("start: user=%s source=%s paid=%s", message.from_user.id, source, user.paid)

    # Прямая ссылка на интенсив ведёт в его ветку, минуя главное меню.
    # Проверяем ДО ветки оплативших: купивший практики, кликнув по ссылке на
    # интенсив, должен попасть на интенсив, а не на экран своих практик.
    if (command.args or "").strip() == INTENSIVE_PAYLOAD:
        await message.answer(
            it.MSG_1_INTRO, reply_markup=keyboards.kb_intensive_intro()
        )
        return

    # Уже оплатившим — сразу вход в практики (а не воронка заново). Так человек
    # может вернуться в Mini App в любой момент, даже если закрыл старый чат.
    if user.paid:
        await message.answer(texts.MSG_6_PAID, reply_markup=keyboards.kb_open_practices())
        return

    # Сообщение №1 — Приветствие + главное меню.
    await message.answer(texts.MSG_1_WELCOME, reply_markup=keyboards.kb_main_menu())


@dp.message(Command("menu"))
async def on_menu(message: Message, state: FSMContext) -> None:
    """Меню доступно в любой момент, а не только на первом /start."""
    await state.clear()
    await get_or_create_user(message.from_user.id)
    await message.answer(texts.MSG_MENU, reply_markup=keyboards.kb_main_menu())


@dp.message(Command("id"))
async def on_id(message: Message) -> None:
    """Подсказывает Telegram ID — нужен, чтобы прописать ADMIN_CHAT_ID."""
    await message.answer(f"Ваш Telegram ID: <code>{message.from_user.id}</code>")


@dp.callback_query(F.data == "start_funnel")
async def on_start_funnel(callback: CallbackQuery) -> None:
    # Кнопка «Блок медитаций» в меню -> Сообщение №2, Презентация продукта.
    await callback.message.answer(
        texts.MSG_2_PRESENTATION, reply_markup=keyboards.kb_take_7()
    )
    await callback.answer()


@dp.callback_query(F.data == "show_paywall")
async def on_show_paywall(callback: CallbackQuery) -> None:
    # Сообщение №3 — Экран перед оплатой. Отсюда стартуют напоминания.
    await mark_payment_screen_shown(callback.from_user.id)
    schedule_payment_reminders(callback.from_user.id)
    await callback.message.answer(texts.MSG_3_PAYWALL, reply_markup=keyboards.kb_pay())
    await callback.answer()


@dp.callback_query(F.data == "pay")
async def on_pay(callback: CallbackQuery) -> None:
    user_id = callback.from_user.id
    row_id = await create_payment_row(user_id, settings.price_rub)

    # --- Заглушка оплаты (тест Mini App без реальной ЮKassa) ---
    if settings.payments_are_stubbed:
        stub_id = f"stub_{row_id}"
        await attach_yookassa_id(row_id, stub_id, "succeeded")
        # Тот же путь, что и после реального вебхука: paid=true, отмена
        # напоминаний, Сообщение №6 с кнопкой открытия Mini App.
        await grant_access(user_id, stub_id)
        await callback.answer("Тестовая оплата прошла ✅")
        log.info("STUB payment succeeded for user=%s", user_id)
        return

    return_url = settings.webapp_url  # после оплаты вернём в Mini App
    try:
        # SDK ЮKassa синхронный (requests + внутренние ретраи). Вызываем его в
        # отдельном потоке, иначе при медленном/троттлящем API он блокирует весь
        # event loop — вместе с ним замирают HTTP-сервер (вебхук) и Telegram-
        # polling, и бот выглядит «упавшим». to_thread оставляет loop живым.
        result = await asyncio.to_thread(
            create_payment,
            telegram_id=user_id,
            internal_payment_id=row_id,
            return_url=return_url,
        )
    except Exception:  # noqa: BLE001
        log.exception("Ошибка создания платежа ЮKassa для user=%s", user_id)
        await callback.answer(
            "Не удалось создать платёж. Попробуйте ещё раз позже.", show_alert=True
        )
        return

    await attach_yookassa_id(row_id, result["id"], result["status"])
    # Подстраховка на случай, если вебхук не настроен/не дойдёт: фоновый опрос
    # статуса платежа сам выдаст доступ, когда оплата пройдёт.
    start_payment_poll(result["id"], user_id)
    await callback.message.answer(
        "Нажмите кнопку ниже, чтобы перейти к оплате 👇",
        reply_markup=keyboards.kb_pay_link(result["confirmation_url"]),
    )
    await callback.answer()


def build_bot() -> Bot:
    # Если задан TELEGRAM_PROXY_URL — весь трафик к api.telegram.org идёт через
    # прокси (нужно, когда провайдер сервера блокирует подсети Telegram).
    session = AiohttpSession(proxy=settings.telegram_proxy_url) if settings.telegram_proxy_url else None
    return Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def build_dispatcher() -> Dispatcher:
    # Роутер интенсива подключаем один раз, на старте.
    if intensive.router not in dp.sub_routers:
        dp.include_router(intensive.router)
    return dp
