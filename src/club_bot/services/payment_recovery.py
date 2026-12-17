"""Read-only recovery of existing paid checkout links; never grant entitlement."""
from html import escape
from urllib.parse import quote
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from club_bot.domain.enums import CheckoutStatus, PaymentStatus
from club_bot.domain.payments import canonical_wayforpay_order_reference
from club_bot.domain.rules import as_utc
from club_bot.models import CheckoutSession, Payment


async def recovery_details(
    factory: async_sessionmaker[AsyncSession], bot_username: str, reference: str,
) -> str:
    reference = reference.strip()
    if not reference or len(reference) > 256 or any(c.isspace() for c in reference):
        return "Надішліть лише номер замовлення WayForPay, без пробілів і додаткового тексту."
    canonical = canonical_wayforpay_order_reference(reference)
    async with factory() as session:
        checkout = await session.scalar(select(CheckoutSession).where(
            CheckoutSession.order_reference == canonical,
        ).options(selectinload(CheckoutSession.plan), selectinload(CheckoutSession.user)))
        if checkout is None:
            return "Замовлення не знайдено. Перевірте номер WayForPay (не номер фіскального чека)."
        payments = list((await session.scalars(select(Payment).where(
            Payment.checkout_session_id == checkout.id,
        ))).all())
        approved = any(
            p.order_reference == canonical and p.status == PaymentStatus.APPROVED
            and p.failure_reason is None and p.amount == checkout.amount
            and p.currency == checkout.currency for p in payments
        )
        date = (as_utc(checkout.paid_at).astimezone(ZoneInfo("Europe/Kyiv"))
                .strftime("%d.%m.%Y %H:%M") if checkout.paid_at else "—")
        text = (
            f"Замовлення: <code>{escape(canonical)}</code>\n"
            f"Тариф: {escape(checkout.plan.name)}\n"
            f"Перша сума: {checkout.amount} {escape(checkout.currency)}\n"
            f"Дата оплати (Київ): {date}\n"
            f"Стан: {escape(checkout.status.value)}\n\n"
        )
        if canonical.startswith("TEST-"):
            return text + "Тестова оплата. Відновлення production-доступу недоступне."
        if checkout.user_id is not None:
            owner = str(checkout.user.telegram_id) if checkout.user else "невідомий"
            return text + (
                f"Оплату вже прив’язано до Telegram ID: <code>{owner}</code>.\n"
                "Посилання не видається. Власник може відкрити бот і натиснути «Увійти в КЛУБ». "
                "Доступ залежить від чинного оплаченого періоду."
            )
        if (not approved or checkout.status not in (CheckoutStatus.PAID, CheckoutStatus.CLAIMED)
                or any(p.status == PaymentStatus.REFUNDED for p in payments)):
            return text + (
                "Немає підтвердженої оплати для відновлення або є повернення коштів. "
                "Посилання не видається."
            )
        url = f"https://t.me/{bot_username}?start=claim_{quote(checkout.public_token, safe='')}"
        return text + (
            "✅ Оплату підтверджено, до Telegram ще не прив’язано.\n\n"
            "Звірте покупця з оплатою. Надішліть йому лише це персональне посилання:\n"
            f"<code>{escape(url)}</code>\n\n"
            "Покупець має відкрити посилання та натиснути «Старт». Не відкривайте його "
            "зі свого акаунта: перший акаунт стане власником оплати. Не публікуйте посилання.\n"
            "Відновлення не подовжує оплачений період: він рахується від оплати. "
            "Якщо період уже закінчився, посилання не гарантує чинного доступу."
        )
