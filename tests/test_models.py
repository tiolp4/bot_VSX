"""Tests for DB models creation and constraints."""
import pytest
from sqlalchemy import select

from bot.db.models import User, VlessKey, KeyType, Payment, PaymentStatus


@pytest.mark.asyncio
async def test_create_user(session, make_user):
    user = await make_user(tg_id=999)
    assert user.id is not None
    assert user.tg_id == 999
    assert user.trial_used is False
    assert user.is_banned is False
    assert user.referral_rewarded is False
    assert user.referrer_id is None


@pytest.mark.asyncio
async def test_create_user_with_referrer(session, make_user):
    referrer = await make_user(tg_id=111)
    user = await make_user(tg_id=222, referrer_id=111)
    assert user.referrer_id == 111


@pytest.mark.asyncio
async def test_unique_tg_id(session, make_user):
    await make_user(tg_id=555)
    with pytest.raises(Exception):
        await make_user(tg_id=555)


@pytest.mark.asyncio
async def test_create_vless_key(session):
    key = VlessKey(key_type=KeyType.WHITELIST, vless_link="vless://test-key-abc")
    session.add(key)
    await session.commit()
    await session.refresh(key)

    assert key.id is not None
    assert key.is_used is False
    assert key.assigned_to is None
    assert key.key_type == KeyType.WHITELIST


@pytest.mark.asyncio
async def test_create_payment(session, make_user):
    user = await make_user()
    payment = Payment(
        user_id=user.id,
        amount=150.0,
        status=PaymentStatus.PENDING,
        screenshot_file_id="test_file_id",
    )
    session.add(payment)
    await session.commit()
    await session.refresh(payment)

    assert payment.id is not None
    assert payment.status == PaymentStatus.PENDING
    assert payment.amount == 150.0
