"""Tests for payment service and referral bonus."""
import pytest
from bot.db.models import PaymentStatus, PlanType
from bot.services.payment import create_payment, confirm_payment, reject_payment, get_pending_payments
from bot.services.subscription import get_active_subscription


@pytest.mark.asyncio
async def test_create_payment(session, make_user):
    user = await make_user()
    payment = await create_payment(session, user, "screenshot_123")

    assert payment.id is not None
    assert payment.status == PaymentStatus.PENDING
    assert payment.amount == 150  # default from config
    assert payment.screenshot_file_id == "screenshot_123"


@pytest.mark.asyncio
async def test_create_payment_custom_amount(session, make_user):
    user = await make_user()
    payment = await create_payment(session, user, "screen", amount=135)

    assert payment.amount == 135


@pytest.mark.asyncio
async def test_confirm_payment(session, make_user, make_keys, mock_bot):
    await make_keys(1)
    user = await make_user()
    payment = await create_payment(session, user, "screen")

    result = await confirm_payment(session, payment.id, mock_bot)
    assert result is not None
    assert result.status == PaymentStatus.CONFIRMED
    assert result.confirmed_at is not None

    # User should now have active subscription
    sub = await get_active_subscription(session, user)
    assert sub is not None


@pytest.mark.asyncio
async def test_confirm_payment_no_keys(session, make_user, mock_bot):
    """Payment stays PENDING if no keys available."""
    user = await make_user()
    payment = await create_payment(session, user, "screen")

    result = await confirm_payment(session, payment.id, mock_bot)
    assert result is None

    # Payment should revert to PENDING
    from sqlalchemy import select
    from bot.db.models import Payment
    p = (await session.execute(select(Payment).where(Payment.id == payment.id))).scalar_one()
    assert p.status == PaymentStatus.PENDING


@pytest.mark.asyncio
async def test_reject_payment(session, make_user):
    user = await make_user()
    payment = await create_payment(session, user, "screen")

    result = await reject_payment(session, payment.id)
    assert result is not None
    assert result.status == PaymentStatus.REJECTED


@pytest.mark.asyncio
async def test_reject_already_rejected(session, make_user):
    user = await make_user()
    payment = await create_payment(session, user, "screen")
    await reject_payment(session, payment.id)

    result = await reject_payment(session, payment.id)
    assert result is None  # can't reject twice


@pytest.mark.asyncio
async def test_get_pending_payments(session, make_user):
    user = await make_user()
    await create_payment(session, user, "s1")
    await create_payment(session, user, "s2")

    pending = await get_pending_payments(session)
    assert len(pending) == 2


@pytest.mark.asyncio
async def test_referral_bonus_on_confirm(session, make_user, make_keys, mock_bot):
    """Referrer gets +14 days when invitee's first payment is confirmed."""
    await make_keys(2)  # need 2 pairs: one for referrer, one for invitee

    referrer = await make_user(tg_id=5001, username="referrer")
    # Give referrer an active sub first (so extend works)
    from bot.services.subscription import activate_subscription
    await activate_subscription(session, referrer, PlanType.PAID)
    ref_sub = await get_active_subscription(session, referrer)
    original_expires = ref_sub.expires_at

    # Create invitee with referrer
    invitee = await make_user(tg_id=5002, username="invitee", referrer_id=5001)

    # Add more keys for invitee
    await make_keys(1)

    payment = await create_payment(session, invitee, "screen")
    await confirm_payment(session, payment.id, mock_bot)

    # Referrer's sub should be extended by 14 days
    await session.refresh(ref_sub)
    from datetime import timedelta
    assert ref_sub.expires_at >= original_expires + timedelta(days=14)

    # Invitee should be marked as referral_rewarded
    await session.refresh(invitee)
    assert invitee.referral_rewarded is True


@pytest.mark.asyncio
async def test_referral_bonus_only_once(session, make_user, make_keys, mock_bot):
    """Referral bonus is given only on first payment."""
    await make_keys(3)

    referrer = await make_user(tg_id=6001)
    from bot.services.subscription import activate_subscription
    await activate_subscription(session, referrer, PlanType.PAID)
    ref_sub = await get_active_subscription(session, referrer)

    invitee = await make_user(tg_id=6002, referrer_id=6001)

    # First payment → bonus
    await make_keys(1)
    p1 = await create_payment(session, invitee, "s1")
    await confirm_payment(session, p1.id, mock_bot)
    await session.refresh(ref_sub)
    after_first = ref_sub.expires_at

    # Second payment → NO bonus (already rewarded)
    await make_keys(1)
    p2 = await create_payment(session, invitee, "s2")
    # Need to manually set invitee's sub as expired to allow new payment
    invitee_sub = await get_active_subscription(session, invitee)
    if invitee_sub:
        invitee_sub.is_active = False
        await session.commit()
    await confirm_payment(session, p2.id, mock_bot)

    await session.refresh(ref_sub)
    assert ref_sub.expires_at == after_first  # no change
