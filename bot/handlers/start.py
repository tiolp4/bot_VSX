import logging
import html

from aiogram import Router, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import config
from bot.db.models import User
from bot.keyboards.reply import main_menu_kb, admin_menu_kb

logger = logging.getLogger(__name__)

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, session: AsyncSession, db_user: User, command: CommandObject):
    is_admin = message.from_user.id in config.admin_ids
    kb = admin_menu_kb() if is_admin else main_menu_kb()

    # Handle referral deep link: /start ref_123456
    if command.args and command.args.startswith("ref_"):
        try:
            referrer_tg_id = int(command.args[4:])
            # Don't allow self-referral
            if referrer_tg_id != message.from_user.id and db_user.referrer_id is None:
                # Check referrer exists
                ref_result = await session.execute(
                    select(User).where(User.tg_id == referrer_tg_id)
                )
                referrer = ref_result.scalar_one_or_none()
                if referrer and not referrer.is_banned:
                    db_user.referrer_id = referrer_tg_id
                    await session.commit()
                    logger.info(f"Referral: user {message.from_user.id} invited by {referrer_tg_id}")
        except (ValueError, TypeError):
            pass

    safe_name = html.escape(message.from_user.first_name or "")

    await message.answer(
        f"👋 <b>Добро пожаловать, {safe_name}!</b>\n\n"
        f"🛡 <b>VSX service</b> — ваш персональный шлюз в свободный интернет.\n\n"
        f"💎 <b>Наши тарифы:</b>\n"
        f"• <b>Подписка (30 дней)</b> — <b>{config.subscription_price}₽</b>\n"
        f"  ├ 🚀 Высокая скорость\n"
        f"  └ 🌐 Безлимитный трафик\n\n"
        f"• <b>Пробный период ({config.trial_days} дня)</b> — <b>бесплатно</b>\n"
        f"  └ 🔒 Доступ ко всем серверам\n\n"
        f"Выберите действие в меню ниже 👇",
        reply_markup=kb,
        parse_mode="HTML",
    )


@router.message(F.text == "↩️ Меню пользователя")
async def switch_to_user_menu(message: Message):
    is_admin = message.from_user.id in config.admin_ids
    await message.answer("Главное меню:", reply_markup=main_menu_kb(is_admin=is_admin))


@router.message(F.text == "🔧 Админ-панель")
async def switch_to_admin_menu(message: Message):
    if message.from_user.id not in config.admin_ids:
        return
    await message.answer("Админ-панель:", reply_markup=admin_menu_kb())
