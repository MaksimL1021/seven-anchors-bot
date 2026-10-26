"""Операции с БД поверх session_scope()."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db import session_scope
from app.models import IntensiveRegistration, Payment, ReminderState, User
from app.unlock import next_unlock_at


async def get_or_create_user(telegram_id: int, source: str = "direct") -> User:
    # Устойчиво к гонке: два параллельных /start от нового пользователя
    # (напр. пересланный после рестарта бэклог апдейтов) оба видят user=None и
    # пытаются вставить одну строку → UNIQUE violation. Ловим и перечитываем.
    try:
        async with session_scope() as s:
            user = await s.get(User, telegram_id)
            if user is None:
                user = User(telegram_id=telegram_id, source=source)
                s.add(user)
                s.add(ReminderState(user_id=telegram_id))
                await s.flush()
            # source фиксируем только при ПЕРВОМ /start (не перетираем на повторных).
            return user
    except IntegrityError:
        # Строку успел создать конкурентный обработчик — просто читаем её.
        async with session_scope() as s:
            return await s.get(User, telegram_id)


async def get_user(telegram_id: int) -> User | None:
    async with session_scope() as s:
        return await s.get(User, telegram_id)


async def mark_payment_screen_shown(telegram_id: int) -> datetime:
    """Фиксируем момент показа экрана оплаты (точка отсчёта напоминаний)."""
    now = datetime.now(timezone.utc)
    async with session_scope() as s:
        rs = await s.get(ReminderState, telegram_id)
        if rs is None:
            rs = ReminderState(user_id=telegram_id)
            s.add(rs)
        rs.payment_screen_at = now
        rs.canceled = False
        # Сбрасываем флаги, если пользователь заново пришёл к оплате.
        rs.reminder1_sent = False
        rs.reminder2_sent = False
    return now


async def create_payment_row(
    telegram_id: int, amount: int, product: str = "practices"
) -> int:
    async with session_scope() as s:
        p = Payment(user_id=telegram_id, amount=amount, status="created", product=product)
        s.add(p)
        await s.flush()
        return p.id


async def attach_yookassa_id(payment_row_id: int, yk_id: str, status: str) -> None:
    async with session_scope() as s:
        p = await s.get(Payment, payment_row_id)
        if p:
            p.yookassa_payment_id = yk_id
            p.status = status


async def get_reminder_state(telegram_id: int) -> ReminderState | None:
    async with session_scope() as s:
        return await s.get(ReminderState, telegram_id)


async def mark_reminder_sent(telegram_id: int, which: int) -> None:
    async with session_scope() as s:
        rs = await s.get(ReminderState, telegram_id)
        if rs is None:
            return
        if which == 1:
            rs.reminder1_sent = True
        elif which == 2:
            rs.reminder2_sent = True


async def cancel_reminders_in_db(telegram_id: int) -> None:
    async with session_scope() as s:
        rs = await s.get(ReminderState, telegram_id)
        if rs:
            rs.canceled = True


async def find_user_by_yookassa_id(yk_id: str) -> tuple[User, Payment] | None:
    async with session_scope() as s:
        stmt = select(Payment).where(Payment.yookassa_payment_id == yk_id)
        payment = (await s.execute(stmt)).scalar_one_or_none()
        if payment is None:
            return None
        user = await s.get(User, payment.user_id)
        return (user, payment) if user else None


async def mark_paid(telegram_id: int, yk_id: str) -> tuple[User, bool] | None:
    """Идемпотентно помечаем оплату успешной.

    Возвращает (user, newly_paid). newly_paid=True только при ПЕРВОМ переходе
    в статус «оплачено» — по нему решаем, слать ли Сообщение №6 (защита от
    дублей при повторных вебхуках).
    """
    now = datetime.now(timezone.utc)
    async with session_scope() as s:
        user = await s.get(User, telegram_id)
        if user is None:
            return None

        # Обновляем статус платежа.
        stmt = select(Payment).where(Payment.yookassa_payment_id == yk_id)
        payment = (await s.execute(stmt)).scalar_one_or_none()
        if payment:
            payment.status = "succeeded"

        newly_paid = not user.paid
        if newly_paid:
            user.paid = True
            user.paid_at = now
            user.current_day = 1
            user.next_unlock_at = next_unlock_at(user, now)

        rs = await s.get(ReminderState, telegram_id)
        if rs:
            rs.canceled = True
        return user, newly_paid


# --------------------- Интенсив «Мне можно» ---------------------

async def get_or_create_registration(telegram_id: int) -> IntensiveRegistration:
    """Анкета интенсива. Создаётся в момент нажатия «Записаться»."""
    try:
        async with session_scope() as s:
            reg = await s.get(IntensiveRegistration, telegram_id)
            if reg is None:
                reg = IntensiveRegistration(telegram_id=telegram_id, status="started")
                s.add(reg)
                await s.flush()
            return reg
    except IntegrityError:
        async with session_scope() as s:
            return await s.get(IntensiveRegistration, telegram_id)


async def get_registration(telegram_id: int) -> IntensiveRegistration | None:
    async with session_scope() as s:
        return await s.get(IntensiveRegistration, telegram_id)


async def update_registration(telegram_id: int, **fields) -> IntensiveRegistration | None:
    """Точечное обновление анкеты. Статус 'paid' не понижаем."""
    async with session_scope() as s:
        reg = await s.get(IntensiveRegistration, telegram_id)
        if reg is None:
            return None
        new_status = fields.get("status")
        if new_status and reg.status == "paid" and new_status != "refunded":
            fields.pop("status")
        for key, value in fields.items():
            setattr(reg, key, value)
        return reg


async def mark_intensive_paid(
    telegram_id: int, yk_id: str
) -> tuple[IntensiveRegistration, bool] | None:
    """Идемпотентно помечает оплату интенсива.

    Второй элемент — True только при ПЕРВОМ подтверждении: по нему решаем,
    слать ли Сообщение №7 и уведомление администратору (вебхук и фоновый
    опрос могут сработать оба).
    """
    async with session_scope() as s:
        reg = await s.get(IntensiveRegistration, telegram_id)
        if reg is None:
            return None
        if reg.status == "paid":
            return reg, False
        reg.status = "paid"
        reg.paid_at = datetime.now(timezone.utc)
        reg.yookassa_payment_id = yk_id
        return reg, True


async def get_payment_by_yookassa_id(yk_id: str) -> Payment | None:
    async with session_scope() as s:
        result = await s.execute(
            select(Payment).where(Payment.yookassa_payment_id == yk_id)
        )
        return result.scalar_one_or_none()


async def list_registrations() -> list[IntensiveRegistration]:
    """Все анкеты интенсива — для выгрузки администратору (п.10 ТЗ)."""
    async with session_scope() as s:
        result = await s.execute(
            select(IntensiveRegistration).order_by(IntensiveRegistration.registered_at)
        )
        return list(result.scalars().all())
