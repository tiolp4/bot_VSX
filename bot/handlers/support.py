import re
import html

from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import MessageOriginUser

from bot.config import config
from bot.keyboards.reply import main_menu_kb

import logging

router = Router()
logger = logging.getLogger(__name__)

# Regex to extract user ID from our meta message ("🆔 ID: `123456`")
_RE_USER_ID = re.compile(r"🆔\s*ID:\s*`?(\d+)`?")


class SupportStates(StatesGroup):
    waiting_support_message = State()


@router.callback_query(F.data == "support_send_msg")
async def support_send_msg_start(callback: CallbackQuery, state: FSMContext):
    """User clicked 'Отправить сообщение в ТП' — enter state to receive message."""
    await state.set_state(SupportStates.waiting_support_message)
    await callback.message.answer(
        "✏️ <b>Введите ваше сообщение</b> и отправьте его сюда.\n\n"
        "Для отмены отправьте /cancel",
        parse_mode="HTML",
        reply_markup=main_menu_kb(is_admin=callback.from_user.id in config.admin_ids),
    )
    await callback.answer("✏️ Введите сообщение")


@router.message(SupportStates.waiting_support_message, Command("cancel"))
async def support_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "❌ Отправка отменена.",
        reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
    )


@router.message(SupportStates.waiting_support_message, F.chat.type == "private")
async def support_chat(message: Message, state: FSMContext, bot: Bot):
    """
    Принимает сообщение в техподдержку только после нажатия кнопки.
    Пересылает сообщение админам.
    """
    user_id = message.from_user.id

    # Админ в режиме поддержки — игнорируем (пусть отвечает Reply на пересланные сообщения)
    if user_id in config.admin_ids:
        await state.clear()
        await message.answer("ℹ️ Ответы пользователям — только через Reply на пересланные сообщения.")
        return

    await state.clear()

    uname = f"@{message.from_user.username}" if message.from_user.username else "нет username"

    for admin_id in config.admin_ids:
        try:
            await message.forward(admin_id)
            await bot.send_message(
                admin_id,
                f"👤 <b>Сообщение от:</b> {html.escape(message.from_user.full_name)} ({uname})\n"
                f"🆔 ID: <code>{user_id}</code>\n\n"
                f"↩️ Ответьте (Reply) на это сообщение или на пересланное — ответ уйдёт пользователю.",
                parse_mode="HTML",
            )
        except Exception:
            pass

    await message.answer(
        "📨 <b>Сообщение отправлено.</b>\nАдминистратор ответит вам в ближайшее время.",
        parse_mode="HTML",
        reply_markup=main_menu_kb(is_admin=message.from_user.id in config.admin_ids),
    )


def _get_target_user_from_reply(reply_to: Message) -> int | None:
    """Extract target user ID from replied message (forward or our meta)."""
    if not reply_to:
        return None
    # 1) Reply to forwarded message — get from forward_origin
    if reply_to.forward_origin and isinstance(reply_to.forward_origin, MessageOriginUser):
        return reply_to.forward_origin.sender_user.id
    # 2) Reply to our meta message — parse ID from text
    if reply_to.text:
        m = _RE_USER_ID.search(reply_to.text)
        if m:
            return int(m.group(1))
    if reply_to.caption:
        m = _RE_USER_ID.search(reply_to.caption)
        if m:
            return int(m.group(1))
    return None


@router.message(F.chat.type == "private", F.reply_to_message)
async def admin_reply_to_user(message: Message, bot: Bot):
    """
    Админ ответил (Reply) на пересланное сообщение или на наше — пересылаем ответ пользователю.
    """
    if message.from_user.id not in config.admin_ids:
        return

    target_id = _get_target_user_from_reply(message.reply_to_message)
    if not target_id:
        await message.answer(
            "⚠️ Ответьте (Reply) на пересланное сообщение от пользователя "
            "или на сообщение с ID пользователя.",
        )
        return

    try:
        # Отправляем ответ пользователю (копируем текст/медиа)
        if message.text:
            await bot.send_message(
                target_id,
                f"👨‍💻 <b>Ответ поддержки:</b>\n\n{html.escape(message.text)}",
                parse_mode="HTML",
            )
        elif message.photo:
            await bot.send_photo(
                target_id,
                photo=message.photo[-1].file_id,
                caption=f"👨‍💻 <b>Ответ поддержки:</b>\n\n{html.escape(message.caption or '')}",
                parse_mode="HTML",
            )
        elif message.document:
            await bot.send_document(
                target_id,
                document=message.document.file_id,
                caption=f"👨‍💻 <b>Ответ поддержки:</b>\n\n{html.escape(message.caption or '')}",
                parse_mode="HTML",
            )
        else:
            await message.answer("⚠️ Отправьте текст, фото или документ для ответа.")
            return

        await message.answer(f"✅ Ответ отправлен пользователю `{target_id}`.")
    except Exception as e:
        await message.answer(f"❌ Ошибка отправки: {e}")


