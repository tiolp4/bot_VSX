from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import config
from bot.db.models import Payment, PaymentStatus, User, PlanType
from bot.services.subscription import (
    activate_subscription,
    extend_subscription,
    get_active_subscription,
)
from bot.utils.time import utcnow


async def create_payment(
    session: AsyncSession,
    user: User,
    screenshot_file_id: str | None,
    amount: float | None = None,
) -> Payment:
    """Create a pending payment request. amount defaults to config.subscription_price."""
    payment = Payment(
        user_id=user.id,
        amount=amount if amount is not None else config.subscription_price,
        status=PaymentStatus.PENDING,
        screenshot_file_id=screenshot_file_id,
    )
    session.add(payment)
    await session.commit()
    await session.refresh(payment)
    return payment


async def confirm_payment(session: AsyncSession, payment_id: int, bot) -> Payment | None:
    """Confirm a payment: activate subscription and handle referral bonus."""
    result = await session.execute(
        select(Payment).where(Payment.id == payment_id)
    )
    payment = result.scalar_one_or_none()
    if payment is None or payment.status != PaymentStatus.PENDING:
        return None

    payment.status = PaymentStatus.CONFIRMED
    payment.confirmed_at = utcnow()

    # Get user
    user_result = await session.execute(
        select(User).where(User.id == payment.user_id)
    )
    user = user_result.scalar_one_or_none()
    if user is None:
        return None

    # Renewal: if user has active sub → extend. Else → activate new (with new keys)
    active_sub = await get_active_subscription(session, user)
    if active_sub:
        sub = await extend_subscription(session, user, config.paid_days)
    else:
        sub = await activate_subscription(session, user, PlanType.PAID)

    if sub is None:
        # No keys available — revert payment status
        payment.status = PaymentStatus.PENDING
        await session.commit()
        # Alert admins about key shortage
        if bot:
            for aid in config.admin_ids:
                try:
                    await bot.send_message(
                        aid,
                        f"🚨 <b>Ключи закончились!</b>\n"
                        f"Не удалось выдать ключи по платежу #{payment.id} "
                        f"(юзер <code>{user.tg_id}</code>).\n"
                        f"Загрузите ключи и подтвердите повторно.",
                        parse_mode="HTML",
                    )
                except Exception:
                    pass
        return None

    # ── Referral bonus ──────────────────────────────────────────
    # Give +14 days to referrer on user's FIRST confirmed payment
    if user.referrer_id and not user.referral_rewarded:
        user.referral_rewarded = True

        # Find referrer
        ref_result = await session.execute(
            select(User).where(User.tg_id == user.referrer_id)
        )
        referrer = ref_result.scalar_one_or_none()

        if referrer and not referrer.is_banned:
            ref_sub = await get_active_subscription(session, referrer)
            bonus_days = config.referral_bonus_days

            if ref_sub:
                # Referrer has active sub → extend it
                ref_sub = await extend_subscription(session, referrer, bonus_days)
                if bot:
                    try:
                        await bot.send_message(
                            referrer.tg_id,
                            f"🎉 <b>Бонус за реферала!</b>\n\n"
                            f"Ваш друг оплатил подписку. "
                            f"Вам начислено <b>+{bonus_days} дней</b>!\n"
                            f"📅 Подписка до: {ref_sub.expires_at.strftime('%d.%m.%Y %H:%M')} UTC",
                            parse_mode="HTML",
                        )
                    except Exception:
                        pass
            else:
                # Referrer has NO active sub → alert admins for manual key issue
                if bot:
                    for aid in config.admin_ids:
                        try:
                            ref_uname = f"@{referrer.username}" if referrer.username else f"ID:{referrer.tg_id}"
                            await bot.send_message(
                                aid,
                                f"🔗 <b>Реферальный бонус (нужны ключи!)</b>\n\n"
                                f"Пользователь <code>{user.tg_id}</code> оплатил подписку.\n"
                                f"Его реферер: {ref_uname} (<code>{referrer.tg_id}</code>)\n"
                                f"У реферера <b>нет</b> активной подписки.\n\n"
                                f"⚠️ Выдайте ему ключи вручную на <b>{bonus_days} дней</b>.",
                                parse_mode="HTML",
                            )
                        except Exception:
                            pass
                    try:
                        await bot.send_message(
                            referrer.tg_id,
                            f"🎉 <b>Бонус за реферала!</b>\n\n"
                            f"Ваш друг оплатил подписку. "
                            f"Вам положено <b>+{bonus_days} дней</b>!\n"
                            f"Администратор выдаст ключи в ближайшее время.",
                            parse_mode="HTML",
                        )
                    except Exception:
                        pass

    await session.commit()
    return payment


async def reject_payment(session: AsyncSession, payment_id: int) -> Payment | None:
    """Reject a payment request."""
    result = await session.execute(
        select(Payment).where(Payment.id == payment_id)
    )
    payment = result.scalar_one_or_none()
    if payment is None or payment.status != PaymentStatus.PENDING:
        return None

    payment.status = PaymentStatus.REJECTED
    await session.commit()
    return payment


async def get_pending_payments(session: AsyncSession) -> list[Payment]:
    """Get all pending payments."""
    result = await session.execute(
        select(Payment)
        .where(Payment.status == PaymentStatus.PENDING)
        .order_by(Payment.created_at.asc())
    )
    return list(result.scalars().all())


async def get_payment_stats(session: AsyncSession) -> dict:
    """Get payment statistics."""
    total = await session.scalar(
        select(func.count()).select_from(Payment)
    )
    confirmed = await session.scalar(
        select(func.count()).select_from(Payment).where(
            Payment.status == PaymentStatus.CONFIRMED
        )
    )
    pending = await session.scalar(
        select(func.count()).select_from(Payment).where(
            Payment.status == PaymentStatus.PENDING
        )
    )
    revenue = await session.scalar(
        select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.status == PaymentStatus.CONFIRMED
        )
    )
    return {
        "total": total or 0,
        "confirmed": confirmed or 0,
        "pending": pending or 0,
        "revenue": revenue or 0,
    }
