from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import config
from bot.db.models import Subscription, User, PlanType
from bot.services.vless import assign_keys
from bot.utils.time import utcnow


async def activate_subscription(
    session: AsyncSession, user: User, plan_type: PlanType
) -> Subscription | None:
    """Activate a subscription for a user. Returns None if no keys available."""
    if plan_type == PlanType.TRIAL:
        days = config.trial_days
    else:
        days = config.paid_days

    wl_key, reg_key = await assign_keys(session, user.id)
    if wl_key is None or reg_key is None:
        return None

    now = utcnow()
    sub = Subscription(
        user_id=user.id,
        plan_type=plan_type,
        started_at=now,
        expires_at=now + timedelta(days=days),
        is_active=True,
        whitelist_key_id=wl_key.id,
        regular_key_id=reg_key.id,
    )
    session.add(sub)

    if plan_type == PlanType.TRIAL:
        user.trial_used = True

    await session.commit()
    await session.refresh(sub)
    return sub


async def extend_subscription(session: AsyncSession, user: User, days: int) -> Subscription | None:
    """Extend the user's active subscription by N days.
    If no active subscription, returns None.
    """
    sub = await get_active_subscription(session, user)
    if sub is None:
        return None

    sub.expires_at = sub.expires_at + timedelta(days=days)
    await session.commit()
    await session.refresh(sub)
    return sub


async def get_active_subscription(session: AsyncSession, user: User) -> Subscription | None:
    """Get user's currently active subscription."""
    now = utcnow()
    result = await session.execute(
        select(Subscription)
        .where(
            Subscription.user_id == user.id,
            Subscription.is_active == True,
            Subscription.expires_at > now,
        )
        .order_by(Subscription.expires_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def check_trial_available(session: AsyncSession, user: User) -> bool:
    """Check if user can activate trial."""
    return not user.trial_used
