import html
from datetime import timedelta

from aiogram import Router, F
from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import config
from bot.db.models import User, ScheduledDeletion
from bot.keyboards.reply import main_menu_kb
from bot.services.subscription import get_active_subscription
from bot.utils.time import utcnow

router = Router()


@router.message(F.text == "👤 Мой профиль")
async def my_profile(message: Message, session: AsyncSession, db_user: User):
    sub = await get_active_subscription(session, db_user)

    if sub:
        remaining = (sub.expires_at - utcnow()).days
        status = "💎 Премиум" if sub.plan_type.value == "paid" else "🎁 Пробный"
        sub_info = (
            f"📈 Статус: <b>{status}</b>\n"
            f"📅 Истекает: {sub.expires_at.strftime('%d.%m.%Y %H:%M')} UTC\n"
            f"⏳ Осталось: {remaining} дн."
        )
    else:
        sub_info = "🔴 Нет активной подписки"

    await message.answer(
        f"👤 <b>Ваш кабинет</b>\n\n"
        f"🆔 ID: <code>{db_user.tg_id}</code>\n"
        f"📧 Юзер: <code>{html.escape(db_user.username or 'не указан')}</code>\n"
        f"🗓 В системе с: {db_user.created_at.strftime('%d.%m.%Y')}\n\n"
        f"💳 <b>Информация о подписке:</b>\n{sub_info}",
        reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
        parse_mode="HTML",
    )


@router.message(F.text == "🔑 Мои ключи")
async def my_keys(message: Message, session: AsyncSession, db_user: User):
    sub = await get_active_subscription(session, db_user)

    if not sub:
        await message.answer(
            "❌ <b>Активная подписка не обнаружена.</b>\n\n"
            "Приобретите доступ или активируйте бесплатный период.",
            reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
            parse_mode="HTML",
        )
        return

    wl_link = sub.whitelist_key.vless_link if sub.whitelist_key else "—"
    reg_link = sub.regular_key.vless_link if sub.regular_key else "—"

    remaining = (sub.expires_at - utcnow()).days

    msg = await message.answer(
        f"🔑 <b>Персональные ключи доступа</b>\n\n"
        f"⏳ Срок действия: до <b>{sub.expires_at.strftime('%d.%m.%Y %H:%M')}</b> UTC\n"
        f"📅 Осталось: {remaining} дн.\n\n"
        f"🔒 <b>Whitelist (Hiddify/v2ray):</b>\n<code>{wl_link}</code>\n\n"
        f"🌐 <b>Основной прокси:</b>\n<code>{reg_link}</code>\n\n"
        f"💡 <i>Скопируйте ссылку и импортируйте в ваш VPN-клиент.</i>\n\n"
        f"⚠️ <b>Внимание: сообщение будет удалено через 60 секунд!</b>",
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


@router.message(F.text == "🛠 Тех. поддержка")
async def tech_support(message: Message):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Написать в поддержку", callback_data="support_send_msg")],
    ])
    await message.answer(
        "🛠 <b>Служба поддержки</b>\n\n"
        "Если у вас возникли вопросы или трудности с настройкой, "
        "нажмите кнопку ниже — ваше сообщение будет отправлено оператору.",
        parse_mode="HTML",
        reply_markup=kb,
    )


@router.message(F.text == "🔗 Моя реферальная ссылка")
async def my_referral_link(message: Message, session: AsyncSession, db_user: User):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

    bot_info = await message.bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start=ref_{db_user.tg_id}"

    # Count invited users
    invited_count = await session.scalar(
        select(func.count()).select_from(User).where(User.referrer_id == db_user.tg_id)
    )

    await message.answer(
        f"🔗 <b>Ваша реферальная ссылка:</b>\n\n"
        f"<code>{ref_link}</code>\n\n"
        f"👥 Приглашено: <b>{invited_count or 0}</b> чел.\n\n"
        f"💎 За каждого друга, который <b>оплатит</b> подписку, "
        f"вы получите <b>+{config.referral_bonus_days} дней</b> к подписке!",
        parse_mode="HTML",
        reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
    )
