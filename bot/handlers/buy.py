import logging
import html
from datetime import timedelta

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import config
from bot.db.models import User, PlanType, Payment, PaymentStatus, ScheduledDeletion
from bot.keyboards.inline import confirm_buy_kb
from bot.keyboards.reply import main_menu_kb
from bot.services.subscription import (
    activate_subscription,
    check_trial_available,
    get_active_subscription,
)
from bot.services.payment import create_payment
from bot.utils.security import payment_limiter, trial_limiter
from bot.utils.time import utcnow

logger = logging.getLogger(__name__)

router = Router()


class BuyStates(StatesGroup):
    waiting_receipt = State()


def _format_card(card: str) -> str:
    """Format card number with spaces for readability."""
    if not card or len(card) < 4:
        return card or "не указана"
    return " ".join(card[i:i+4] for i in range(0, len(card), 4))


@router.message(F.text == "🛒 Купить подписку")
async def buy_subscription(message: Message, session: AsyncSession, db_user: User):
    active = await get_active_subscription(session, db_user)
    if active:
        remaining = (active.expires_at - utcnow()).days
        await message.answer(
            f"ℹ️ У вас уже есть активная подписка.\n"
            f"Осталось дней: {remaining}\n\n"
            f"Если хотите продлить — дождитесь окончания текущей подписки.",
            reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
        )
        return

    # Check for unprocessed pending payments (anti-spam)
    pending = await session.scalar(
        select(func.count()).select_from(Payment).where(
            Payment.user_id == db_user.id,
            Payment.status == PaymentStatus.PENDING,
        )
    )
    if pending and pending > 0:
        await message.answer(
            "⏳ У вас уже есть заявка на оплату.\n"
            "Дождитесь её обработки администратором.",
            reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
        )
        return

    card = _format_card(config.card_number)
    await message.answer(
        f"💳 <b>Оформление подписки</b>\n\n"
        f"💎 <b>Премиум доступ на 30 дней</b>\n"
        f"• Скорость: без ограничений\n"
        f"• Трафик: безлимитный\n"
        f"• Поддержка: 24/7\n\n"
        f"💰 К оплате: <b>{config.subscription_price}₽</b>\n\n"
        f"<b>Реквизиты для перевода (СПБ):</b>\n"
        f"<code>{card}</code>\n\n"
        f"⚠️ После оплаты нажмите кнопку ниже и <b>прикрепите скриншот чека</b>.",
        reply_markup=confirm_buy_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "send_receipt")
async def ask_receipt(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "📸 Отправьте скриншот чека об оплате (фото):"
    )
    await state.set_state(BuyStates.waiting_receipt)
    await callback.answer()


@router.callback_query(F.data == "cancel_buy")
async def cancel_buy(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer(
        "❌ Покупка отменена.",
        reply_markup=main_menu_kb(is_admin=callback.from_user.id in config.admin_ids),
    )
    await callback.answer()


@router.message(BuyStates.waiting_receipt, F.photo)
async def receive_receipt(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    db_user: User,
):
    # Rate limit: max 3 payment requests per 5 min (admins exempt)
    is_admin = message.from_user.id in config.admin_ids
    if not is_admin and not payment_limiter.is_allowed(message.from_user.id):
        wait = payment_limiter.remaining_seconds(message.from_user.id)
        await message.answer(
            f"⚠️ Слишком много заявок. Подождите {wait} сек.",
            reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
        )
        await state.clear()
        return

    # Check duplicate pending payment
    pending = await session.scalar(
        select(func.count()).select_from(Payment).where(
            Payment.user_id == db_user.id,
            Payment.status == PaymentStatus.PENDING,
        )
    )
    if pending and pending > 0:
        await message.answer(
            "⏳ У вас уже есть необработанная заявка.",
            reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
        )
        await state.clear()
        return

    file_id = message.photo[-1].file_id

    # Check for discounted renewal amount in state
    state_data = await state.get_data()
    custom_amount = state_data.get("renewal_amount")
    caption_extra = " (скидка)" if custom_amount else ""

    payment = await create_payment(session, db_user, file_id, amount=custom_amount)

    logger.info(
        f"Payment #{payment.id} created by user {message.from_user.id} "
        f"(@{message.from_user.username}) amount={payment.amount}"
    )

    await message.answer(
        f"✅ Заявка #{payment.id} создана!\n\n"
        f"Ожидайте подтверждения от администратора.\n"
        f"Обычно это занимает не более 15 минут.",
        reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
    )
    await state.clear()

    # Notify admins
    for admin_id in config.admin_ids:
        try:
            from bot.keyboards.inline import payment_review_kb

            uname = f"@{html.escape(message.from_user.username)}" if message.from_user.username else "нет"
            await message.bot.send_photo(
                chat_id=admin_id,
                photo=file_id,
                caption=(
                    f"💰 <b>Новая заявка на оплату #{payment.id}</b>{caption_extra}\n\n"
                    f"👤 Пользователь: {html.escape(message.from_user.first_name)}\n"
                    f"🆔 ID: <code>{message.from_user.id}</code>\n"
                    f"📧 Username: {uname}\n"
                    f"💵 Сумма: {payment.amount}₽"
                ),
                reply_markup=payment_review_kb(payment.id),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error(f"Failed to notify admin {admin_id}: {e}")


@router.message(BuyStates.waiting_receipt)
async def receipt_not_photo(message: Message):
    await message.answer(
        "❌ Пожалуйста, отправьте именно <b>фото</b> (скриншот чека).",
        parse_mode="HTML",
    )


# ── Trial ──────────────────────────────────────────────────────────────


@router.message(F.text == "🎁 Пробный период")
async def trial_period(message: Message, session: AsyncSession, db_user: User):
    is_admin = message.from_user.id in config.admin_ids
    if not await check_trial_available(session, db_user):
        await message.answer(
            "❌ Вы уже использовали пробный период.",
            reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
        )
        return

    # Extra rate limit for trial activation (admins exempt)
    if not is_admin and not trial_limiter.is_allowed(message.from_user.id):
        await message.answer(
            "⚠️ Попробуйте позже.",
            reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
        )
        return

    active = await get_active_subscription(session, db_user)
    if active:
        await message.answer(
            "ℹ️ У вас уже есть активная подписка.",
            reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
        )
        return

    sub = await activate_subscription(session, db_user, PlanType.TRIAL)
    if sub is None:
        await message.answer(
            "😔 К сожалению, сейчас нет доступных ключей. Попробуйте позже.",
            reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
        )
        # Alert admins
        for aid in config.admin_ids:
            try:
                await message.bot.send_message(
                    aid,
                    f"🚨 <b>Ключи закончились!</b>\n"
                    f"Пользователь <code>{message.from_user.id}</code> не смог активировать триал.\n"
                    f"Срочно загрузите ключи!",
                    parse_mode="HTML",
                )
            except Exception:
                pass
        return

    logger.info(f"Trial activated for user {message.from_user.id}")

    wl_link = sub.whitelist_key.vless_link if sub.whitelist_key else "—"
    reg_link = sub.regular_key.vless_link if sub.regular_key else "—"

    msg = await message.answer(
        f"🎉 <b>Пробный период активирован!</b>\n\n"
        f"📅 Срок: {config.trial_days} дня\n"
        f"📊 Whitelist: {config.trial_whitelist_gb} ГБ\n"
        f"🌐 Основной прокси: безлимит\n\n"
        f"🔑 <b>Ваши ключи:</b>\n\n"
        f"<b>Whitelist:</b>\n<code>{wl_link}</code>\n\n"
        f"<b>Основной прокси:</b>\n<code>{reg_link}</code>\n\n"
        f"Скопируйте ссылку и вставьте в ваш клиент.\n\n"
        f"⚠️ <b>Сообщение удалится через 60 сек!</b>",
        reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
        parse_mode="HTML",
    )

    # Schedule deletion
    session.add(ScheduledDeletion(
        chat_id=msg.chat.id,
        message_id=msg.message_id,
        delete_at=utcnow() + timedelta(seconds=60)
    ))
    await session.commit()




@router.callback_query(F.data == "renew_discount")
async def renew_with_discount(
    callback: CallbackQuery,
    session: AsyncSession,
    db_user: User,
    state: FSMContext,
):
    """Handle early renewal with discount — put user in state to receive receipt."""
    # Check if user has active sub (can only renew early if sub is still active)
    active = await get_active_subscription(session, db_user)
    if not active:
        await callback.answer(
            "❌ Скидка доступна только при активной подписке.",
            show_alert=True,
        )
        return

    # Check for existing pending payment
    pending = await session.scalar(
        select(func.count()).select_from(Payment).where(
            Payment.user_id == db_user.id,
            Payment.status == PaymentStatus.PENDING,
        )
    )
    if pending and pending > 0:
        await callback.answer(
            "⏳ У вас уже есть необработанная заявка.",
            show_alert=True,
        )
        return

    discount = config.renewal_discount_percent
    discounted_price = int(config.subscription_price * (100 - discount) / 100)

    # Put user in state to receive receipt (don't create payment yet)
    await state.set_state(BuyStates.waiting_receipt)
    await state.update_data(renewal_amount=discounted_price)

    await callback.message.answer(
        f"🎉 <b>Продление со скидкой {discount}%!</b>\n\n"
        f"💵 Сумма к оплате: <b>{discounted_price}₽</b>\n"
        f"💳 Карта: <code>{_format_card(config.card_number)}</code>\n\n"
        f"📸 Отправьте скриншот чека об оплате (фото):",
        parse_mode="HTML",
    )
    await callback.answer("📸 Отправьте чек")

