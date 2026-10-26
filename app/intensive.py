"""Ветка интенсива «Мне можно»: презентация → анкета → согласие → оплата.

Отдельный Router, подключаемый в bot.py. Воронка практик не затрагивается:
у интенсива своя анкета (IntensiveRegistration), свой платёж
(Payment.product='intensive') и свои статусы.
"""
from __future__ import annotations

import asyncio
import csv
import io
import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from app import intensive_texts as it
from app import keyboards, texts
from app.config import settings
from app.models import INTENSIVE_STATUSES
from app.payments import create_payment
from app.payment_poller import start_payment_poll
from app.repo import (
    attach_yookassa_id,
    create_payment_row,
    get_or_create_registration,
    get_or_create_user,
    get_registration,
    list_registrations,
    update_registration,
)
from app.scheduler import cancel_intensive_reminder, schedule_intensive_reminder

log = logging.getLogger(__name__)

router = Router(name="intensive")

# Имя длиннее этого обрезаем — защита от простыни вместо имени.
NAME_MAX_LEN = 64


class Signup(StatesGroup):
    waiting_name = State()
    waiting_username = State()


def _clean_name(raw: str) -> str:
    return " ".join(raw.split())[:NAME_MAX_LEN]


def _clean_username(raw: str) -> str:
    return raw.strip().lstrip("@")[:64]


async def _show_consent(message: Message, name: str) -> None:
    """Сообщение №5 — подтверждение участия и согласие."""
    await message.answer(it.msg_5_confirm(name), reply_markup=keyboards.kb_consent())


# ----------------------- Презентация -----------------------

@router.callback_query(F.data == "intensive")
async def on_intensive(callback: CallbackQuery, state: FSMContext) -> None:
    # Возврат в начало ветки прерывает незаконченный ввод анкеты.
    await state.clear()
    await callback.message.answer(
        it.MSG_1_INTRO, reply_markup=keyboards.kb_intensive_intro()
    )
    await callback.answer()


@router.callback_query(F.data == "int_program")
async def on_program(callback: CallbackQuery) -> None:
    await callback.message.answer(
        it.MSG_2_PROGRAM, reply_markup=keyboards.kb_intensive_program()
    )
    await callback.answer()


@router.callback_query(F.data == "int_home")
async def on_home(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.answer(
        texts.MSG_MENU, reply_markup=keyboards.kb_main_menu()
    )
    await callback.answer()


# ----------------------- Анкета -----------------------

@router.callback_query(F.data == "int_signup")
async def on_signup(callback: CallbackQuery, state: FSMContext) -> None:
    """Сообщение №3 — начало регистрации, спрашиваем имя."""
    user_id = callback.from_user.id
    await get_or_create_user(user_id)
    reg = await get_or_create_registration(user_id)

    # Уже оплативший повторно не регистрируется — сразу подтверждение.
    if reg.status == "paid":
        await callback.message.answer(
            it.msg_7_paid(reg.name or "Здравствуйте"),
            reply_markup=keyboards.kb_intensive_paid(),
        )
        await callback.answer()
        return

    # Анкета уже заполнена (напр. вернулись по напоминанию) — не спрашиваем заново.
    if reg.name:
        await _show_consent(callback.message, reg.name)
        await callback.answer()
        return

    await state.set_state(Signup.waiting_name)
    await callback.message.answer(it.MSG_3_ASK_NAME)
    await callback.answer()


@router.message(Signup.waiting_name, F.text)
async def on_name(message: Message, state: FSMContext) -> None:
    """Сообщение №4 — сохранили имя, подтверждаем Telegram-контакт."""
    name = _clean_name(message.text)
    if not name:
        await message.answer(it.MSG_3_ASK_NAME)
        return

    username = message.from_user.username
    await update_registration(
        message.from_user.id, name=name, username=username, status="registered"
    )
    await state.clear()

    if username:
        await message.answer(
            it.msg_4_confirm_contact(name, username),
            reply_markup=keyboards.kb_confirm_contact(has_username=True),
        )
    else:
        await message.answer(
            it.msg_4_no_username(name),
            reply_markup=keyboards.kb_confirm_contact(has_username=False),
        )


@router.callback_query(F.data == "int_contact_edit")
async def on_contact_edit(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Signup.waiting_username)
    await callback.message.answer(
        it.MSG_ASK_USERNAME, reply_markup=keyboards.kb_ask_username()
    )
    await callback.answer()


@router.message(Signup.waiting_username, F.text)
async def on_username(message: Message, state: FSMContext) -> None:
    username = _clean_username(message.text)
    await state.clear()
    reg = await update_registration(message.from_user.id, username=username or None)
    name = (reg.name if reg else None) or "Здравствуйте"
    await _show_consent(message, name)


@router.callback_query(F.data == "int_contact_ok")
async def on_contact_ok(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    reg = await get_registration(callback.from_user.id)
    name = (reg.name if reg else None) or "Здравствуйте"
    await _show_consent(callback.message, name)
    await callback.answer()


# ----------------------- Согласие и оплата -----------------------

@router.callback_query(F.data == "int_consent")
async def on_consent(callback: CallbackQuery) -> None:
    """Фиксируем согласие (п.10.9 ТЗ) и показываем экран оплаты."""
    from datetime import datetime, timezone

    user_id = callback.from_user.id
    await update_registration(
        user_id,
        consent_at=datetime.now(timezone.utc),
        status="awaiting_payment",
        reminder_sent=False,
    )
    # Напоминание через 24 ч, если оплата так и не случится (п.9 ТЗ).
    schedule_intensive_reminder(user_id)

    await callback.message.answer(
        it.MSG_6_PAYMENT, reply_markup=keyboards.kb_intensive_pay()
    )
    await callback.answer()


@router.callback_query(F.data == "int_pay")
async def on_pay(callback: CallbackQuery) -> None:
    user_id = callback.from_user.id
    reg = await get_registration(user_id)
    if reg is None:
        await callback.answer("Начните регистрацию заново", show_alert=True)
        return

    amount = settings.intensive_price_rub
    row_id = await create_payment_row(user_id, amount, product="intensive")

    if settings.payments_are_stubbed:
        from app.access import grant_intensive

        stub_id = f"stub_int_{row_id}"
        await attach_yookassa_id(row_id, stub_id, "succeeded")
        await grant_intensive(user_id, stub_id)
        await callback.answer("Тестовая оплата прошла ✅")
        log.info("STUB intensive payment succeeded for user=%s", user_id)
        return

    try:
        # Синхронный SDK ЮKassa — только в отдельном потоке, иначе встаёт
        # весь event loop (см. комментарий в bot.on_pay).
        result = await asyncio.to_thread(
            create_payment,
            telegram_id=user_id,
            internal_payment_id=row_id,
            return_url=settings.public_base_url or settings.webapp_url,
            amount_rub=amount,
            description=settings.intensive_title,
        )
    except Exception:  # noqa: BLE001
        log.exception("Ошибка создания платежа за интенсив, user=%s", user_id)
        await update_registration(user_id, status="payment_failed")
        await callback.message.answer(
            it.MSG_8_PAYMENT_FAILED, reply_markup=keyboards.kb_intensive_failed()
        )
        await callback.answer()
        return

    await attach_yookassa_id(row_id, result["id"], result["status"])
    start_payment_poll(result["id"], user_id, product="intensive")
    await callback.message.answer(
        "Нажмите кнопку ниже, чтобы перейти к оплате 👇",
        reply_markup=keyboards.kb_intensive_pay_link(result["confirmation_url"]),
    )
    await callback.answer()


@router.callback_query(F.data == "int_no_remind")
async def on_no_remind(callback: CallbackQuery) -> None:
    await update_registration(callback.from_user.id, reminder_opted_out=True)
    cancel_intensive_reminder(callback.from_user.id)
    await callback.message.answer(it.MSG_REMINDER_STOPPED)
    await callback.answer()


# ----------------------- Выгрузка для администратора -----------------------

EXPORT_HEADER = [
    "Имя",
    "Telegram username",
    "Telegram ID",
    "Дата и время регистрации",
    "Статус регистрации",
    "Статус оплаты",
    "Сумма, ₽",
    "Дата оплаты",
    "ID транзакции",
    "Согласие (дата и время)",
]


def _fmt(dt) -> str:  # noqa: ANN001
    return dt.strftime("%d.%m.%Y %H:%M") if dt else ""


@router.message(Command("export"))
async def on_export(message: Message) -> None:
    """CSV со всеми анкетами интенсива (п.10 ТЗ). Только для администратора."""
    if message.from_user.id not in settings.admin_ids:
        return

    rows = await list_registrations()
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(EXPORT_HEADER)
    for r in rows:
        writer.writerow([
            r.name or "",
            f"@{r.username}" if r.username else "",
            r.telegram_id,
            _fmt(r.registered_at),
            INTENSIVE_STATUSES.get(r.status, r.status),
            "Оплачено" if r.status == "paid" else "Не оплачено",
            r.amount,
            _fmt(r.paid_at),
            r.yookassa_payment_id or "",
            _fmt(r.consent_at),
        ])

    # BOM — чтобы Excel не ломал кириллицу при открытии CSV.
    data = buf.getvalue().encode("utf-8-sig")
    await message.answer_document(
        BufferedInputFile(data, filename="intensive_registrations.csv"),
        caption=f"Анкет всего: {len(rows)}. Оплачено: {sum(1 for r in rows if r.status == 'paid')}.",
    )
