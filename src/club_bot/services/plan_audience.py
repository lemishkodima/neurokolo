from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from club_bot.domain.enums import CheckoutStatus, SubscriptionStatus
from club_bot.domain.rules import utc_now
from club_bot.models import CheckoutSession, Plan, Subscription, User
from club_bot.repositories import UserRepository

AUDIENCES = {
    "all": "Усі користувачі",
    "new": "Нові — ще не оплачували",
    "trial_used": "Вже використали тріал",
    "active": "Мають чинний доступ",
    "expired": "Доступ завершився",
    "selected": "Лише вказані Telegram ID",
    "link": "Лише за посиланням",
}


async def can_buy_plan(
    session: AsyncSession, plan: Plan, telegram_id: int | None,
    *, grace_hours: int = 24, for_menu: bool = False,
) -> bool:
    if not plan.is_active:
        return False
    audience = plan.audience or "all"
    if audience == "all":
        return True
    if telegram_id is not None and telegram_id in (plan.audience_telegram_ids or []):
        return True
    if audience == "link":
        return not for_menu
    # Unknown buyers cannot prove membership of a restricted audience.
    if telegram_id is None or audience == "selected":
        return False
    if audience == "trial_used":
        return await UserRepository(session).has_used_trial(telegram_id)
    paid = await session.scalar(
        select(CheckoutSession.id).join(User, User.id == CheckoutSession.user_id).where(
            User.telegram_id == telegram_id,
            CheckoutSession.status.in_([CheckoutStatus.PAID, CheckoutStatus.CLAIMED]),
        ).limit(1)
    ) is not None
    if audience == "new":
        return not paid
    active = await session.scalar(
        select(Subscription.id).join(User, User.id == Subscription.user_id).where(
            User.telegram_id == telegram_id,
            Subscription.status.in_([SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE]),
            Subscription.current_period_end > utc_now() - timedelta(hours=grace_hours),
        ).limit(1)
    ) is not None
    if audience == "active":
        return active
    if audience == "expired":
        return paid and not active
    return False


def parse_telegram_ids(text: str) -> list[int]:
    if text.strip() == "-":
        return []
    parts = text.replace(",", " ").split()
    if not parts or len(parts) > 100:
        raise ValueError("Вкажіть від 1 до 100 ID або «-», щоб очистити список.")
    if any(not part.isascii() or not part.isdigit() for part in parts):
        raise ValueError("Потрібні числові Telegram ID, не @username.")
    ids = sorted({int(part) for part in parts})
    if any(not 0 < value < 2**52 for value in ids):
        raise ValueError("Telegram ID має бути додатним числом, меншим за 2⁵².")
    return ids
