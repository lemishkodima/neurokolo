from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from club_bot.bot.system_router import review_join_request, system_router, track_member_moderation
from club_bot.db import create_engine, create_session_factory
from club_bot.domain.enums import MembershipStatus, ResourceType, SubscriptionStatus
from club_bot.domain.rules import utc_now
from club_bot.models import (
    Base,
    Plan,
    ResourceMembership,
    Subscription,
    TelegramResource,
    User,
)
from club_bot.services.access import AccessRecoveryError, AccessService


class FakeBot:
    status = "left"

    async def get_chat_member(self, **kwargs: Any) -> SimpleNamespace:
        return SimpleNamespace(status=self.status)

    async def unban_chat_member(self, **kwargs: Any) -> None:
        assert kwargs["only_if_banned"] is True
        self.status = "left"

    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []
        self.revoked: list[tuple[int, str]] = []
        self.approved: list[tuple[int, int]] = []
        self.declined: list[tuple[int, int]] = []

    async def create_chat_invite_link(self, **kwargs: Any) -> SimpleNamespace:
        self.created.append(kwargs)
        return SimpleNamespace(invite_link=f"https://t.me/+personal-{len(self.created)}")

    async def revoke_chat_invite_link(self, *, chat_id: int, invite_link: str) -> None:
        self.revoked.append((chat_id, invite_link))

    async def approve_chat_join_request(self, *, chat_id: int, user_id: int) -> None:
        self.approved.append((chat_id, user_id))

    async def decline_chat_join_request(self, *, chat_id: int, user_id: int) -> None:
        self.declined.append((chat_id, user_id))


async def _access_service(
    tmp_path: Path,
) -> tuple[
    AsyncEngine,
    async_sessionmaker[AsyncSession],
    AccessService,
    FakeBot,
    object,
]:
    engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'join-requests.db'}")
    session_factory = create_session_factory(engine)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with session_factory() as session, session.begin():
        resource = TelegramResource(
            code="community",
            name="Community",
            chat_id=-100123,
            resource_type=ResourceType.SUPERGROUP,
        )
        plan = Plan(
            code="base",
            name="Base",
            price=990,
            currency="UAH",
            resources=[resource],
        )
        user = User(
            telegram_id=123,
            first_name="Member",
            referral_code="MEMBER123",
        )
        session.add_all([resource, plan, user])
        await session.flush()
        subscription = Subscription(
            user_id=user.id,
            plan_id=plan.id,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=utc_now(),
            current_period_end=utc_now() + timedelta(days=30),
            billing_amount=990,
            billing_currency="UAH",
            provider_subscription_id="CLUB-JOIN",
        )
        session.add(subscription)
        await session.flush()
        subscription_id = subscription.id
    bot = FakeBot()
    access = AccessService(
        session_factory,
        bot,  # type: ignore[arg-type]
        invite_ttl_seconds=3600,
        grace_period_hours=0,
    )
    return engine, session_factory, access, bot, subscription_id


async def test_join_request_invite_reuses_current_link_and_approves_only_owner(
    tmp_path: Path,
) -> None:
    engine, session_factory, access, bot, _subscription_id = await _access_service(tmp_path)

    first = await access.create_invites(123)
    second = await access.create_invites(123)

    assert first[0].url == "https://t.me/+personal-1"
    assert second[0].url == first[0].url
    assert len(bot.created) == 1
    assert bot.created[0]["creates_join_request"] is True
    assert "member_limit" not in bot.created[0]
    assert bot.revoked == []

    assert await access.handle_join_request(
        chat_id=-100123,
        telegram_id=123,
        invite_link=second[0].url,
    )
    assert bot.approved == [(-100123, 123)]
    assert bot.declined == []
    assert bot.revoked[-1] == (-100123, second[0].url)

    async with session_factory() as session:
        membership = await session.scalar(select(ResourceMembership))
        assert membership is not None
        assert membership.status == MembershipStatus.ACTIVE
        assert membership.joined_at is not None
        assert membership.invite_link is None
        assert membership.invite_expires_at is None
    await engine.dispose()


async def test_foreign_join_request_is_declined_and_compromised_link_revoked(
    tmp_path: Path,
) -> None:
    engine, session_factory, access, bot, _subscription_id = await _access_service(tmp_path)
    invite = (await access.create_invites(123))[0]

    assert (
        await access.handle_join_request(
            chat_id=-100123,
            telegram_id=999,
            invite_link=invite.url,
        )
        is False
    )
    assert bot.approved == []
    assert bot.declined == [(-100123, 999)]
    assert bot.revoked == [(-100123, invite.url)]

    async with session_factory() as session:
        membership = await session.scalar(select(ResourceMembership))
        assert membership is not None
        assert membership.status == MembershipStatus.INVITED
        assert membership.invite_link is None
        assert membership.invite_expires_at is None
    await engine.dispose()


async def test_join_request_rechecks_entitlement_before_approval(tmp_path: Path) -> None:
    engine, session_factory, access, bot, subscription_id = await _access_service(tmp_path)
    invite = (await access.create_invites(123))[0]
    async with session_factory() as session, session.begin():
        subscription = await session.get(Subscription, subscription_id)
        assert subscription is not None
        subscription.current_period_end = utc_now() - timedelta(seconds=1)

    assert (
        await access.handle_join_request(
            chat_id=-100123,
            telegram_id=123,
            invite_link=invite.url,
        )
        is False
    )
    assert bot.approved == []
    assert bot.declined == [(-100123, 123)]
    assert bot.revoked == [(-100123, invite.url)]
    await engine.dispose()


async def test_system_router_forwards_join_request_identity_and_link() -> None:
    class FakeAccessService:
        def __init__(self) -> None:
            self.request: dict[str, object] | None = None

        async def handle_join_request(self, **kwargs: object) -> bool:
            self.request = kwargs
            return True

        def member_entry_url(self, chat_id: int) -> str:
            assert chat_id == -100123
            return "https://t.me/+forum-entry"

    access = FakeAccessService()
    event = SimpleNamespace(
        chat=SimpleNamespace(id=-100123, title="Клуб"),
        from_user=SimpleNamespace(id=123),
        invite_link=SimpleNamespace(invite_link="https://t.me/+personal"),
    )

    await review_join_request(
        event,  # type: ignore[arg-type]
        access,  # type: ignore[arg-type]
        SimpleNamespace(send_message=AsyncMock()),  # type: ignore[arg-type]
    )

    assert access.request == {
        "chat_id": -100123,
        "telegram_id": 123,
        "invite_link": "https://t.me/+personal",
    }
    assert "chat_join_request" in system_router.resolve_used_update_types()


async def test_paid_returning_user_is_unbanned_before_invite(tmp_path: Path) -> None:
    engine, _, access, bot, _ = await _access_service(tmp_path)
    bot.status = "kicked"
    await access.record_access_event(-100123, 123, "bot_ban")
    invites = await access.create_invites(123)
    assert bot.status == "left"
    assert invites
    assert await access._owns_ban(-100123, 123)
    await engine.dispose()


async def test_forum_entry_is_only_a_shortcut_for_existing_member(tmp_path: Path) -> None:
    engine, _session_factory, access, bot, _subscription_id = await _access_service(tmp_path)
    try:
        forum_url = "https://t.me/+forum-entry"
        access.forum_entry = (-100123, forum_url)
        pending = await access.create_invites(123)
        assert pending[0].url == "https://t.me/+personal-1"
        assert not pending[0].joined
        for telegram_id in (123, 999):
            assert not await access.handle_join_request(
                chat_id=-100123, telegram_id=telegram_id, invite_link=forum_url,
            )
        assert bot.approved == []
        assert bot.revoked == []
        assert bot.declined == [(-100123, 123), (-100123, 999)]
        bot.status = "member"
        linked = await access.create_invites(123)
        assert linked[0].url == forum_url and linked[0].joined
        assert len(bot.created) == 1
        assert access.member_entry_url(-100456) == "https://t.me/c/456/1"
    finally:
        await engine.dispose()


async def test_existing_member_gets_channel_not_new_invite(tmp_path: Path) -> None:
    engine, _, access, bot, _ = await _access_service(tmp_path)
    bot.status = "member"
    links = await access.create_invites(123)
    assert links[0].joined is True
    assert links[0].url == "https://t.me/c/123/1"
    assert not bot.created
    assert not bot.revoked
    await engine.dispose()


@pytest.mark.parametrize("source", [None, "manual_ban", "manual_unban"])
@pytest.mark.parametrize("alerts_enabled", [True, False])
async def test_unknown_and_manual_bans_are_preserved(
    tmp_path: Path, source: str | None, alerts_enabled: bool
) -> None:
    engine, _, access, bot, _ = await _access_service(tmp_path)
    bot.status = "kicked"
    if source:
        await access.record_access_event(-100123, 123, "bot_ban")
        await access.record_access_event(-100123, 123, "bot_unban")
        await access.record_access_event(-100123, 123, source, actor_id=999)
    admins = SimpleNamespace(list_admins=AsyncMock(return_value=[(999, True)]))
    access.admin_service = admins  # type: ignore[assignment]
    access.admin_alerts_enabled = alerts_enabled
    bot.send_message = AsyncMock()  # type: ignore[attr-defined]
    with pytest.raises(AccessRecoveryError):
        await access.create_invites(123)
    assert bot.status == "kicked"
    assert bot.created == []
    assert bot.send_message.await_count == int(alerts_enabled)  # type: ignore[attr-defined]
    await engine.dispose()


async def test_unban_requires_confirmation_and_can_be_retried(tmp_path: Path) -> None:
    engine, _, access, bot, _ = await _access_service(tmp_path)
    bot.status = "kicked"
    await access.record_access_event(-100123, 123, "bot_ban")
    original = bot.unban_chat_member
    bot.unban_chat_member = AsyncMock()  # type: ignore[method-assign]
    with pytest.raises(AccessRecoveryError):
        await access.create_invites(123)
    assert bot.created == []
    assert await access._owns_ban(-100123, 123)
    bot.unban_chat_member = original  # type: ignore[method-assign]
    assert await access.create_invites(123)
    await engine.dispose()


async def test_returning_ban_after_confirmed_unban_keeps_invite(tmp_path: Path) -> None:
    engine, _, access, bot, _ = await _access_service(tmp_path)
    await access.record_access_event(-100123, 123, "bot_ban")
    bot.status = "kicked"
    first = await access.create_invites(123)
    # Reproduce Telegram reporting kicked again after a successful unban probe.
    bot.status = "kicked"
    second = await access.create_invites(123)
    assert bot.status == "left"
    assert first == second
    assert len(bot.created) == 1
    assert not bot.revoked
    await engine.dispose()


async def test_expired_user_is_not_unbanned_by_join(tmp_path: Path) -> None:
    engine, factory, access, bot, _ = await _access_service(tmp_path)
    await access.record_access_event(-100123, 123, "bot_ban")
    await access.record_access_event(-100123, 123, "bot_unban")
    bot.status = "kicked"
    async with factory() as session, session.begin():
        subscription = await session.scalar(select(Subscription))
        assert subscription
        subscription.status = SubscriptionStatus.EXPIRED
    from club_bot.services.access import AccessDeniedError
    with pytest.raises(AccessDeniedError):
        await access.create_invites(123)
    assert bot.status == "kicked"
    assert not bot.created
    await engine.dispose()


async def test_grant_alert_recovers_once_across_restart(tmp_path: Path) -> None:
    engine, factory, access, bot, _ = await _access_service(tmp_path)
    admins = SimpleNamespace(list_admins=AsyncMock(return_value=[(999, True)]))
    access.admin_service = admins  # type: ignore[assignment]
    bot.send_message = AsyncMock()  # type: ignore[attr-defined]
    bot.status = "kicked"
    for _ in range(2):
        with pytest.raises(AccessRecoveryError):
            await access.create_invites(123)
    assert bot.send_message.await_count == 1
    assert "Помилка видачі" in bot.send_message.call_args.args[1]
    restarted = AccessService(
        factory, bot, invite_ttl_seconds=3600, grace_period_hours=0,
        admin_service=admins,  # type: ignore[arg-type]
    )
    bot.status = "left"
    await restarted.create_invites(123)
    assert bot.send_message.await_count == 2
    assert "Проблему вирішено: видача" in bot.send_message.call_args.args[1]
    await restarted.create_invites(123)
    await restarted.deliver_access_resolutions()
    assert bot.send_message.await_count == 2
    await engine.dispose()


async def test_revoke_alert_and_recovery_delivery_retry(tmp_path: Path) -> None:
    engine, factory, access, bot, subscription_id = await _access_service(tmp_path)
    access.admin_service = SimpleNamespace(  # type: ignore[assignment]
        list_admins=AsyncMock(return_value=[(999, True)]),
    )
    bot.send_message = AsyncMock()  # type: ignore[attr-defined]
    async with factory() as session, session.begin():
        sub = await session.get(Subscription, subscription_id)
        assert sub is not None
        sub.current_period_end = utc_now() - timedelta(days=2)
    bot.ban_chat_member = AsyncMock()  # type: ignore[attr-defined]
    original = bot.unban_chat_member
    bot.unban_chat_member = AsyncMock(side_effect=RuntimeError("transient"))
    assert await access.expire_due(grace_period_hours=0) == 0
    assert "Помилка відкликання" in bot.send_message.call_args.args[1]
    assert "Доєднатися" not in bot.send_message.call_args.args[1]
    await access.expire_due(grace_period_hours=0)
    assert bot.send_message.await_count == 1
    bot.unban_chat_member = original
    assert await access.expire_due(grace_period_hours=0) == 1
    bot.send_message.side_effect = TelegramBadRequest(
        method=SendMessage(chat_id=999, text="test"), message="temporary",
    )
    await access.deliver_access_resolutions()
    bot.send_message.side_effect = None
    await access.deliver_access_resolutions()
    assert "Проблему вирішено: відкликання" in bot.send_message.call_args.args[1]
    count = bot.send_message.await_count
    await access.deliver_access_resolutions()
    assert bot.send_message.await_count == count
    await engine.dispose()


async def test_no_resolution_without_delivered_alert(tmp_path: Path) -> None:
    engine, _, access, bot, _ = await _access_service(tmp_path)
    access.admin_service = SimpleNamespace(  # type: ignore[assignment]
        list_admins=AsyncMock(return_value=[(999, True)]),
    )
    bot.send_message = AsyncMock()  # type: ignore[attr-defined]
    access.admin_alerts_enabled = False
    bot.status = "kicked"
    with pytest.raises(AccessRecoveryError):
        await access.create_invites(123)
    access.admin_alerts_enabled = True
    bot.status = "left"
    await access.create_invites(123)
    bot.send_message.assert_not_awaited()
    await engine.dispose()


async def test_expired_invite_is_replaced(tmp_path: Path) -> None:
    engine, factory, access, bot, _ = await _access_service(tmp_path)
    first = (await access.create_invites(123))[0]
    async with factory() as session, session.begin():
        member = await session.scalar(select(ResourceMembership))
        assert member
        member.invite_expires_at = utc_now() - timedelta(seconds=1)
    second = (await access.create_invites(123))[0]
    assert first.url != second.url
    assert bot.revoked == [(-100123, first.url)]
    await engine.dispose()


async def test_moderation_update_records_manual_actor(tmp_path: Path) -> None:
    engine, _, access, _, _ = await _access_service(tmp_path)
    await access.record_access_event(-100123, 123, "bot_ban")
    event = SimpleNamespace(
        chat=SimpleNamespace(id=-100123), from_user=SimpleNamespace(id=999),
        old_chat_member=SimpleNamespace(status="left"),
        new_chat_member=SimpleNamespace(status="kicked", user=SimpleNamespace(id=123)),
        date=utc_now(),
    )
    await track_member_moderation(event, SimpleNamespace(id=888), access)  # type: ignore[arg-type]
    assert not await access._owns_ban(-100123, 123)
    assert "chat_member" in system_router.resolve_used_update_types()
    await engine.dispose()


async def test_failed_unban_preserves_bot_provenance_after_outer_rollback(tmp_path: Path) -> None:
    engine, factory, access, bot, _ = await _access_service(tmp_path)
    bot.ban_chat_member = AsyncMock()  # type: ignore[attr-defined]
    bot.unban_chat_member = AsyncMock(side_effect=RuntimeError("network"))  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        async with factory() as session, session.begin():
            resource = await session.scalar(select(TelegramResource))
            assert resource
            await access._remove_member(resource, 123)
    assert await access._owns_ban(-100123, 123)
    await engine.dispose()
