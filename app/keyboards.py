"""Инлайн-клавиатуры воронки."""
from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    WebAppInfo,
)

from app import texts
from app.config import settings


def kb_main_menu() -> InlineKeyboardMarkup:
    """Главное меню под Сообщением №1 (и по команде /menu).

    Медитации — единственная кнопка с callback: она открывает воронку
    (Сообщение №2). Остальные две ведут наружу по ссылкам из .env.
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=texts.BTN_MENU_CONSULT, url=settings.link_consult)],
            [InlineKeyboardButton(text=texts.BTN_MENU_MEDITATIONS, callback_data="start_funnel")],
            [InlineKeyboardButton(text=texts.BTN_MENU_CHANNELS, url=settings.link_channels)],
        ]
    )


def kb_take_7() -> InlineKeyboardMarkup:
    # Сообщение №2 -> «Забрать 7 практик за 600 ₽»
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=texts.BTN_TAKE_7, callback_data="show_paywall")]]
    )


def kb_pay() -> InlineKeyboardMarkup:
    # Сообщение №3 -> «Оплатить 600 ₽»
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=texts.BTN_PAY, callback_data="pay")]]
    )


def kb_reminder_1() -> InlineKeyboardMarkup:
    # Сообщение №4 -> «Забрать практики»
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=texts.BTN_TAKE_PRACTICES, callback_data="show_paywall")]]
    )


def kb_reminder_2() -> InlineKeyboardMarkup:
    # Сообщение №5 -> «Хочу начать»
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=texts.BTN_WANT_START, callback_data="show_paywall")]]
    )


def kb_pay_link(confirmation_url: str) -> InlineKeyboardMarkup:
    """Кнопка перехода на страницу оплаты ЮKassa."""
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=texts.BTN_PAY, url=confirmation_url)]]
    )


def kb_open_practices() -> InlineKeyboardMarkup:
    # Сообщение №6 -> «Открыть мои практики 🤍» (открывает Mini App)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=texts.BTN_OPEN_PRACTICES,
                    web_app=WebAppInfo(url=settings.webapp_url),
                )
            ]
        ]
    )
