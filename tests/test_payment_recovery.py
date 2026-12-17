from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select
from test_subscription_flow import database as database
from test_subscription_flow import services as services
from test_trial_checkout import callback, prepare

from club_bot.bot.admin_keyboards import admin_menu
from club_bot.bot.admin_router import find_payment_recovery, open_payment_recovery
from club_bot.domain.enums import CheckoutStatus, PaymentStatus
from club_bot.domain.rules import utc_now
from club_bot.models import CheckoutSession, Payment, Subscription
from club_bot.services.payment_recovery import recovery_details
from club_bot.services.subscriptions import CheckoutNotFoundError


async def test_recovery_and_claim_are_readonly_and_idempotent(database: Any, services: Any) -> None:
    service = await prepare(database, services)
    factory = database[1]
    checkout = await service.create_checkout(
        plan_code="trial", email=None, phone=None, referral_code=None, return_url=None,
    )
    ref = checkout.order_reference
    assert "claim_" not in await recovery_details(factory, "club_bot", ref)
    await service.process_callback(callback(services[2], ref, "10.00"))
    async with factory() as session, session.begin():
        row = await session.scalar(select(CheckoutSession))
        row.expires_at = utc_now() - timedelta(days=2)
        paid_at = row.paid_at
    result = await recovery_details(factory, "club_bot", ref)
    assert checkout.bot_claim_url in result
    assert result == await recovery_details(factory, "club_bot", ref + "_WFPREG-123")
    async with factory() as session:
        assert await session.scalar(select(func.count()).select_from(Subscription)) == 0
        row = await session.scalar(select(CheckoutSession))
        assert row.user_id is None and row.paid_at == paid_at
        token = row.public_token
    first = await service.claim_checkout(token, 501)
    second = await service.claim_checkout(token, 501)
    assert first.subscription.id == second.subscription.id
    assert "claim_" not in await recovery_details(factory, "club_bot", ref)
    assert "501" in await recovery_details(factory, "club_bot", ref)
    with pytest.raises(CheckoutNotFoundError):
        await service.claim_checkout(token, 502)


@pytest.mark.parametrize("case", ["declined", "mismatch", "refunded", "test", "missing_evidence"])
async def test_no_unsafe_recovery(database: Any, services: Any, case: str) -> None:
    service = await prepare(database, services)
    factory = database[1]
    checkout = await service.create_checkout(
        plan_code="trial", email=None, phone=None, referral_code=None, return_url=None,
    )
    ref = checkout.order_reference
    await service.process_callback(callback(
        services[2], ref, "11.00" if case == "mismatch" else "10.00",
        approved=case != "declined",
    ))
    async with factory() as session, session.begin():
        row = await session.scalar(select(CheckoutSession))
        payment = await session.scalar(select(Payment))
        if case == "refunded":
            payment.status = PaymentStatus.REFUNDED
        elif case == "test":
            ref = row.order_reference = "TEST-example"
        elif case == "missing_evidence":
            row.status = CheckoutStatus.PAID
            await session.delete(payment)
    assert "claim_" not in await recovery_details(factory, "club_bot", ref)
    assert "не знайдено" in await recovery_details(factory, "club_bot", "CLUB-unknown")
    assert "без пробілів" in await recovery_details(factory, "club_bot", "wrong input")


async def test_admin_and_private_chat_required() -> None:
    admins = SimpleNamespace(is_admin=AsyncMock(return_value=False))
    service = SimpleNamespace()
    event = SimpleNamespace(from_user=SimpleNamespace(id=5), answer=AsyncMock(),
                            chat=SimpleNamespace(type="private"), text="CLUB-example")
    state = SimpleNamespace(clear=AsyncMock(), set_state=AsyncMock())
    await find_payment_recovery(event, admins, service)
    await open_payment_recovery(event, admins, state)
    state.set_state.assert_not_awaited()
    admins.is_admin.return_value = True
    event.chat.type = "group"
    await find_payment_recovery(event, admins, service)
    assert "особистому чаті" in event.answer.call_args.args[0]
    assert any(b.callback_data == "adm:recover_payment"
               for row in admin_menu().inline_keyboard for b in row)
