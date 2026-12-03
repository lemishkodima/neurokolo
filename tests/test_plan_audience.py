from datetime import timedelta
from pathlib import Path
from runpy import run_path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Chat, Message
from aiogram.types import User as TelegramUser
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, select, text
from test_subscription_flow import database as database
from test_subscription_flow import services as services
from test_trial_checkout import callback, prepare

from club_bot.bot.admin_router import edit_plan_audience, save_plan_audience_ids
from club_bot.bot.admin_states import PlanEditStates
from club_bot.domain.rules import utc_now
from club_bot.models import Plan, Subscription
from club_bot.services.admin import AdminService, CatalogService
from club_bot.services.plan_audience import can_buy_plan, parse_telegram_ids
from club_bot.services.subscriptions import PlanNotFoundError


@pytest.mark.parametrize("mode,anon,new,paid", [
    ("all", True, True, True), ("new", False, True, False),
    ("trial_used", False, False, True), ("active", False, False, True),
    ("expired", False, False, False), ("selected", False, False, False),
    ("link", True, True, True),
])
async def test_audience_checkout_and_menu(
    database: Any, services: Any, mode: str, anon: bool, new: bool, paid: bool,
) -> None:
    service = await prepare(database, services)
    checkout = await service.create_checkout(plan_code="trial", telegram_id=501,
        email=None, phone=None, referral_code=None, return_url=None)
    await service.process_callback(callback(services[2], checkout.order_reference, "10.00"))
    catalog = CatalogService(database[1], default_plan_code="trial")
    plan = (await catalog.list_plans())[0]
    await catalog.configure_audience(plan.id, audience=mode)
    for uid, allowed in [(None, anon), (502, new), (501, paid)]:
        if uid is not None:
            assert bool(await catalog.plans_for_user(uid)) == (allowed and mode != "link")
        kwargs = dict(plan_code="trial", telegram_id=uid, email=None, phone=None,
                      referral_code=None, return_url=None)
        if allowed:
            await service.create_checkout(**kwargs)
        else:
            with pytest.raises(PlanNotFoundError):
                await service.create_checkout(**kwargs)
    # Explicit IDs extend the group, including hidden link-only plans.
    await catalog.configure_audience(plan.id, telegram_ids=[502])
    assert await catalog.plans_for_user(502)
    await service.create_checkout(plan_code="trial", telegram_id=502,
        email=None, phone=None, referral_code=None, return_url=None)
    await catalog.configure_audience(plan.id, telegram_ids=[])
    assert bool(await catalog.plans_for_user(502)) == (new and mode != "link")


async def test_expired_audience_respects_grace_and_paid_checkout_snapshot(
    database: Any, services: Any,
) -> None:
    service = await prepare(database, services)
    checkout = await service.create_checkout(plan_code="trial", telegram_id=501,
        email=None, phone=None, referral_code=None, return_url=None)
    catalog = CatalogService(database[1], default_plan_code="trial")
    plan = (await catalog.list_plans())[0]
    # Restrict AFTER checkout: signed payment must still grant purchased entitlement.
    await catalog.configure_audience(plan.id, audience="selected", telegram_ids=[502])
    await service.process_callback(callback(services[2], checkout.order_reference, "10.00"))
    await catalog.configure_audience(plan.id, audience="expired", telegram_ids=[])
    async with database[1]() as session, session.begin():
        sub = await session.scalar(select(Subscription))
        sub.current_period_end = utc_now() - timedelta(hours=23)
    assert not await catalog.plans_for_user(501)
    async with database[1]() as session, session.begin():
        sub = await session.scalar(select(Subscription))
        sub.current_period_end = utc_now() - timedelta(hours=25)
    assert await catalog.plans_for_user(501)
    async with database[1]() as session:
        saved = await session.get(Plan, plan.id)
        assert not await can_buy_plan(session, saved, None)


@pytest.mark.parametrize("value", ["", "@username", "0", "-12", "1.5", str(2**52)])
def test_invalid_ids(value: str) -> None:
    with pytest.raises(ValueError):
        parse_telegram_ids(value)


def test_ids_are_deduplicated_and_can_be_cleared() -> None:
    assert parse_telegram_ids("123, 456\n123") == [123, 456]
    assert parse_telegram_ids("-") == []


def test_migration_preserves_existing_plan() -> None:
    migration = run_path(str(Path(__file__).parents[1] /
                             "migrations/versions/b9d3e6a85427_plan_audience.py"))
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE plans (id INTEGER PRIMARY KEY, name TEXT)"))
        connection.execute(text("INSERT INTO plans VALUES (1, 'Original')"))
        with Operations.context(MigrationContext.configure(connection)):
            migration["upgrade"]()
        assert connection.execute(text(
            "SELECT id, name, audience, audience_telegram_ids FROM plans"
        )).one() == (1, "Original", "all", "[]")
        with Operations.context(MigrationContext.configure(connection)):
            migration["downgrade"]()
        assert connection.execute(text("SELECT * FROM plans")).one() == (1, "Original")
    engine.dispose()


async def test_admin_audience_authorization_and_back(database: Any, services: Any) -> None:
    await prepare(database, services)
    catalog = CatalogService(database[1], default_plan_code="trial")
    admin = AdminService(database[1], [900])
    plan = (await catalog.list_plans())[0]
    state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=900, user_id=900))
    message = Message(message_id=1, date=utc_now(), chat=Chat(id=900, type="private"),
                      from_user=TelegramUser(id=900, is_bot=False, first_name="Admin"), text="123")
    event = CallbackQuery(id="a", from_user=message.from_user, chat_instance="a",
                          message=message, data=f"adm:audset:{plan.id}:selected")
    with patch.object(Message, "edit_text", new=AsyncMock()), \
            patch.object(Message, "answer", new=AsyncMock()), \
            patch.object(CallbackQuery, "answer", new=AsyncMock()):
        denied = event.model_copy(update={"from_user": TelegramUser(
            id=901, is_bot=False, first_name="Other")})
        await edit_plan_audience(denied, admin, catalog, state)
        assert (await catalog.get_plan(plan.id)).audience == "all"
        await edit_plan_audience(event, admin, catalog, state)
        assert (await catalog.get_plan(plan.id)).audience == "selected"
        await edit_plan_audience(event.model_copy(update={
            "data": f"adm:audids:{plan.id}"}), admin, catalog, state)
        assert await state.get_state() == PlanEditStates.audience_ids.state
        await save_plan_audience_ids(message, admin, catalog, state)
        assert (await catalog.get_plan(plan.id)).audience_telegram_ids == [123]
        await edit_plan_audience(event.model_copy(update={
            "data": f"adm:audids:{plan.id}"}), admin, catalog, state)
        await edit_plan_audience(event.model_copy(update={
            "data": f"adm:aud:{plan.id}"}), admin, catalog, state)
        await save_plan_audience_ids(message.model_copy(update={"text": "456"}),
                                     admin, catalog, state)
        assert (await catalog.get_plan(plan.id)).audience_telegram_ids == [123]
