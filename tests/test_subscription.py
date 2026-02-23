"""Tests for subscription service."""
import pytest
from datetime import timedelta

from bot.db.models import PlanType
from bot.services.subscription import (
    activate_subscription,
    extend_subscription,
    get_active_subscription,
    check_trial_available,
)


@pytest.mark.asyncio
async def test_activate_trial(session, make_user, make_keys):
    await make_keys(1)
    user = await make_user()

    sub = await activate_subscription(session, user, PlanType.TRIAL)
    assert sub is not None
    assert sub.plan_type == PlanType.TRIAL
    assert sub.is_active is True
    assert sub.whitelist_key_id is not None
    assert sub.regular_key_id is not None

    # User should now have trial_used = True
    assert user.trial_used is True


@pytest.mark.asyncio
async def test_activate_paid(session, make_user, make_keys):
    await make_keys(1)
    user = await make_user()

    sub = await activate_subscription(session, user, PlanType.PAID)
    assert sub is not None
    assert sub.plan_type == PlanType.PAID
    assert user.trial_used is False  # paid doesn't set trial_used


@pytest.mark.asyncio
async def test_activate_no_keys(session, make_user):
    """Activation returns None when no keys available."""
    user = await make_user()
    sub = await activate_subscription(session, user, PlanType.TRIAL)
    assert sub is None
    assert user.trial_used is False  # should NOT mark trial as used


@pytest.mark.asyncio
async def test_extend_subscription(session, make_user, make_keys):
    await make_keys(1)
    user = await make_user()

    sub = await activate_subscription(session, user, PlanType.PAID)
    original_expires = sub.expires_at

    extended = await extend_subscription(session, user, 14)
    assert extended is not None
    assert extended.expires_at == original_expires + timedelta(days=14)


@pytest.mark.asyncio
async def test_extend_no_active_sub(session, make_user):
    """Extending without active sub returns None."""
    user = await make_user()
    result = await extend_subscription(session, user, 14)
    assert result is None


@pytest.mark.asyncio
async def test_get_active_subscription(session, make_user, make_keys):
    await make_keys(1)
    user = await make_user()

    # No sub yet
    assert await get_active_subscription(session, user) is None

    # Activate
    await activate_subscription(session, user, PlanType.PAID)
    sub = await get_active_subscription(session, user)
    assert sub is not None
    assert sub.is_active is True


@pytest.mark.asyncio
async def test_check_trial_available(session, make_user, make_keys):
    await make_keys(1)
    user = await make_user()

    assert await check_trial_available(session, user) is True

    await activate_subscription(session, user, PlanType.TRIAL)
    assert await check_trial_available(session, user) is False
