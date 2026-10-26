"""Инлайн-клавиатуры воронки."""
from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    WebAppInfo,
)

from app import intensive_texts as it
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
            [InlineKeyboardButton(text=it.BTN_MENU_INTENSIVE, callback_data="intensive")],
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


# --------------------- Интенсив «Мне можно» ---------------------

def _legal_rows() -> list[list[InlineKeyboardButton]]:
    """Ссылки на условия и политику ПД — только если они заданы в .env."""
    rows: list[list[InlineKeyboardButton]] = []
    if settings.link_terms:
        rows.append([InlineKeyboardButton(text=it.BTN_TERMS, url=settings.link_terms)])
    if settings.link_privacy:
        rows.append([InlineKeyboardButton(text=it.BTN_PRIVACY, url=settings.link_privacy)])
    return rows


def kb_intensive_intro() -> InlineKeyboardMarkup:
    # Сообщение №1 интенсива.
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=it.BTN_PROGRAM, callback_data="int_program")],
            [InlineKeyboardButton(text=it.BTN_SIGNUP, callback_data="int_signup")],
            [InlineKeyboardButton(text=it.BTN_MAIN_MENU, callback_data="int_home")],
        ]
    )


def kb_intensive_program() -> InlineKeyboardMarkup:
    # Сообщение №2 интенсива.
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=it.BTN_SIGNUP_PRICE, callback_data="int_signup")],
            [InlineKeyboardButton(text=it.BTN_BACK, callback_data="intensive")],
        ]
    )


def kb_confirm_contact(has_username: bool) -> InlineKeyboardMarkup:
    # Сообщение №4 интенсива.
    rows = []
    if has_username:
        rows.append([InlineKeyboardButton(text=it.BTN_CONTACT_OK, callback_data="int_contact_ok")])
    rows.append([InlineKeyboardButton(text=it.BTN_CONTACT_EDIT, callback_data="int_contact_edit")])
    if not has_username:
        rows.append([InlineKeyboardButton(text=it.BTN_CONTACT_SKIP, callback_data="int_contact_ok")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def kb_ask_username() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=it.BTN_CONTACT_SKIP, callback_data="int_contact_ok")]
        ]
    )


def kb_consent() -> InlineKeyboardMarkup:
    # Сообщение №5 интенсива: ссылки на условия + согласие.
    rows = _legal_rows()
    rows.append([InlineKeyboardButton(text=it.BTN_CONSENT_PAY, callback_data="int_consent")])
    rows.append([InlineKeyboardButton(text=it.BTN_BACK, callback_data="intensive")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def kb_intensive_pay() -> InlineKeyboardMarkup:
    # Сообщение №6 интенсива.
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=it.BTN_PAY_INTENSIVE, callback_data="int_pay")]
        ]
    )


def kb_intensive_pay_link(confirmation_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=it.BTN_PAY_INTENSIVE, url=confirmation_url)]
        ]
    )


def kb_intensive_paid() -> InlineKeyboardMarkup:
    # Сообщение №7 интенсива.
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=it.BTN_PROGRAM_SHORT, callback_data="int_program")],
            [InlineKeyboardButton(text=it.BTN_HOME, callback_data="int_home")],
        ]
    )


def kb_intensive_failed() -> InlineKeyboardMarkup:
    # Сообщение №8 интенсива.
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=it.BTN_PAY_RETRY, callback_data="int_pay")],
            [InlineKeyboardButton(text=it.BTN_HOME, callback_data="int_home")],
        ]
    )


def kb_intensive_reminder() -> InlineKeyboardMarkup:
    # Сообщение №9 интенсива (напоминание через 24 ч).
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=it.BTN_FINISH_REGISTRATION, callback_data="int_signup")],
            [InlineKeyboardButton(text=it.BTN_REMINDER_STOP, callback_data="int_no_remind")],
        ]
    )
