import logging
import html
from datetime import timedelta

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import config
from bot.db.models import User, Payment, PaymentStatus, Subscription, KeyType, VlessKey, PlanType, ScheduledDeletion
from bot.keyboards.inline import payment_review_kb
from bot.keyboards.reply import admin_menu_kb, main_menu_kb
from bot.utils.time import utcnow
from bot.services.payment import (
    confirm_payment,
    reject_payment,
    get_pending_payments,
    get_payment_stats,
)
from bot.services.vless import add_keys, get_pool_stats, release_keys_to_pool
from bot.utils.security import validate_telegram_id

logger = logging.getLogger(__name__)

router = Router()


class AdminStates(StatesGroup):
    waiting_keys = State()
    waiting_receipt = State()
    waiting_search_user = State()
    waiting_extend_days = State()


def is_admin(user_id: int) -> bool:
    return user_id in config.admin_ids


# ── Payment Management ────────────────────────────────────────────────


@router.message(F.text == "📋 Заявки на оплату")
async def pending_payments(message: Message, session: AsyncSession):
    if not is_admin(message.from_user.id):
        return

    try:
        payments = await get_pending_payments(session)
        if not payments:
            await message.answer("✅ Нет ожидающих заявок.", reply_markup=admin_menu_kb())
            return

        for p in payments:
            try:
                user_result = await session.execute(select(User).where(User.id == p.user_id))
                user = user_result.scalar_one_or_none()
                username = f"@{html.escape(user.username)}" if user and user.username else "нет"
                full_name = html.escape(user.full_name or "Неизвестно") if user else "Неизвестно"
                tg_id = user.tg_id if user else "?"

                caption = (
                    f"💰 <b>Заявка #{p.id}</b>\n"
                    f"👤 {full_name}\n"
                    f"🆔 ID: <code>{tg_id}</code>\n"
                    f"📧 {username}\n"
                    f"💵 {p.amount}₽\n"
                    f"📅 {p.created_at.strftime('%d.%m.%Y %H:%M')}"
                )

                if p.screenshot_file_id:
                    try:
                        await message.answer_photo(
                            photo=p.screenshot_file_id,
                            caption=caption,
                            reply_markup=payment_review_kb(p.id),
                            parse_mode="HTML",
                        )
                    except Exception as e:
                        await message.answer(
                            f"⚠️ Ошибка с фото для заявки #{p.id}: {e}\n" + caption,
                            reply_markup=payment_review_kb(p.id),
                            parse_mode="HTML",
                        )
                else:
                    await message.answer(
                        caption,
                        reply_markup=payment_review_kb(p.id),
                        parse_mode="HTML",
                    )
            except Exception as e:
                logger.error(f"Error processing payment #{p.id}: {e}")
                await message.answer(f"❌ Ошибка при отображении заявки #{p.id}: {e}")
    except Exception as e:
        logger.exception("Critical error in pending_payments handler")
        await message.answer(f"❌ Критическая ошибка в обработчике заявок: {e}")


@router.callback_query(F.data.startswith("pay_confirm:"))
async def confirm_payment_handler(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return

    payment_id = int(callback.data.split(":")[1])
    await state.set_state(AdminStates.waiting_receipt)
    await state.update_data(confirmed_payment_id=payment_id)

    await callback.message.answer(
        f"📎 Для подтверждения оплаты #{payment_id} отправьте <b>чек</b> (фото).",
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(AdminStates.waiting_receipt, F.photo)
async def send_receipt_to_user(message: Message, state: FSMContext, session: AsyncSession):
    if not is_admin(message.from_user.id):
        return

    data = await state.get_data()
    payment_id = data.get("confirmed_payment_id")
    await state.clear()

    if not payment_id:
        await message.answer("❌ Ошибка: не найдена заявка.", reply_markup=admin_menu_kb())
        return

    payment = await confirm_payment(session, payment_id, message.bot)
    if payment is None:
        await message.answer("❌ Ошибка при подтверждении.", reply_markup=admin_menu_kb())
        return

    user = await session.get(User, payment.user_id)

    sub_result = await session.execute(
        select(Subscription)
        .where(Subscription.user_id == user.id, Subscription.is_active == True)
        .order_by(Subscription.expires_at.desc())
        .limit(1)
    )
    sub = sub_result.scalar_one_or_none()

    try:
        await message.bot.send_photo(user.tg_id, photo=message.photo[-1].file_id, caption="🧾 Ваш чек:")
        expires_str = sub.expires_at.strftime('%d.%m.%Y %H:%M') if sub else "—"
        await message.bot.send_message(
            user.tg_id,
            f"✅ <b>Оплата подтверждена!</b>\n"
            f"📅 До: {expires_str} UTC\n\n"
            f"🔑 Ключи доступны в меню «Мои ключи».",
            parse_mode="HTML",
        )
    except Exception as e:
        logger.error(f"Failed to notify user {user.tg_id}: {e}")

    await message.answer("✅ Готово!", reply_markup=admin_menu_kb())


@router.callback_query(F.data.startswith("pay_reject:"))
async def reject_payment_handler(callback: CallbackQuery, session: AsyncSession):
    if not is_admin(callback.from_user.id):
        return

    payment_id = int(callback.data.split(":")[1])
    payment = await reject_payment(session, payment_id)

    if payment:
        user = await session.get(User, payment.user_id)
        try:
            await callback.bot.send_message(user.tg_id, "❌ Ваша заявка отклонена.")
        except Exception:
            pass
    
    await callback.message.answer(f"❌ Заявка #{payment_id} отклонена.")
    await callback.answer()


# ── Statistics ─────────────────────────────────────────────────────────


@router.message(F.text == "📊 Статистика")
async def statistics(message: Message, session: AsyncSession):
    if not is_admin(message.from_user.id):
        return

    user_count = await session.scalar(select(func.count()).select_from(User))
    active_subs = await session.scalar(
        select(func.count()).select_from(Subscription).where(Subscription.is_active == True)
    )
    pay_stats = await get_payment_stats(session)
    pool = await get_pool_stats(session)

    await message.answer(
        f"📊 <b>Статистика</b>\n\n"
        f"👥 Пользователей: {user_count}\n"
        f"✅ Активных подписок: {active_subs}\n\n"
        f"💰 <b>Платежи:</b>\n"
        f"• Выручка: {pay_stats['revenue']}₽\n"
        f"• Оплачено: {pay_stats['confirmed']}\n"
        f"• В ожидании: {pay_stats['pending']}\n\n"
        f"🔑 <b>Пул ключей:</b>\n"
        f"• WL: {pool['whitelist_free']}/{pool['whitelist_total']}\n"
        f"• Прокси: {pool['regular_free']}/{pool['regular_total']}",
        reply_markup=admin_menu_kb(),
        parse_mode="HTML",
    )


# ── User List ──────────────────────────────────────────────────────────


@router.message(F.text == "👥 Пользователи")
async def user_list(message: Message, session: AsyncSession):
    if not is_admin(message.from_user.id):
        return

    users = (await session.execute(
        select(User).order_by(User.id.desc()).limit(20)
    )).scalars().all()

    if not users:
        await message.answer("Нет пользователей.", reply_markup=admin_menu_kb())
        return

    lines = []
    for u in users:
        uname = f"@{html.escape(u.username)}" if u.username else "—"
        ban = " 🔴" if u.is_banned else ""
        lines.append(f"<code>{u.tg_id}</code> {uname}{ban}")

    await message.answer(
        f"👥 <b>Последние {len(users)} пользователей:</b>\n\n" + "\n".join(lines),
        reply_markup=admin_menu_kb(),
        parse_mode="HTML",
    )


# ── Key Upload ─────────────────────────────────────────────────────────


@router.message(F.text == "📤 Загрузить ключи")
async def upload_keys_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return

    await state.set_state(AdminStates.waiting_keys)
    await message.answer(
        "📤 <b>Загрузка ключей</b>\n\n"
        "Отправьте ключи парами (1-я WL, 2-я Прокси).\n"
        "Можно отправить .txt файл.",
        parse_mode="HTML",
    )


@router.message(AdminStates.waiting_keys, (F.document | F.text) & ~F.text.startswith("/"))
async def upload_keys_pairs(message: Message, state: FSMContext, session: AsyncSession):
    if not is_admin(message.from_user.id):
        return

    # Basic extraction
    if message.document:
        file = await message.bot.download(message.document)
        lines = [l.strip() for l in file.read().decode("utf-8").splitlines() if l.strip()]
    else:
        lines = [l.strip() for l in message.text.splitlines() if l.strip()]

    await state.clear()
    
    if len(lines) < 2:
        await message.answer("❌ Минимум 2 строки!")
        return

    wl_keys = [lines[i] for i in range(0, len(lines) - 1, 2)]
    reg_keys = [lines[i] for i in range(1, len(lines), 2)]

    wl_added = await add_keys(session, wl_keys, KeyType.WHITELIST)
    reg_added = await add_keys(session, reg_keys, KeyType.REGULAR)

    await message.answer(
        f"✅ Загружено: WL +{wl_added}, Прокси +{reg_added}",
        reply_markup=admin_menu_kb()
    )


# ── User Search & Management ──────────────────────────────────────────


@router.message(F.text == "🔍 Поиск юзера")
async def search_user_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await state.set_state(AdminStates.waiting_search_user)
    await message.answer("🔍 Введите Telegram ID пользователя:")


async def _render_user_card(session: AsyncSession, user: User) -> tuple[str, InlineKeyboardMarkup]:
    sub_result = await session.execute(
        select(Subscription).where(Subscription.user_id == user.id, Subscription.is_active == True).limit(1)
    )
    sub = sub_result.scalar_one_or_none()

    uname = f"@{html.escape(user.username)}" if user.username else "нет"
    status = "🔴 ЗАБАНЕН" if user.is_banned else "🟢 Активен"

    text = (
        f"👤 <b>Пользователь {user.tg_id}</b>\n\n"
        f"📧 Юзер: {uname}\n"
        f"📊 Статус: {status}\n"
        f"🔒 Триал: {'использован' if user.trial_used else 'доступен'}\n\n"
    )

    if sub:
        remaining = (sub.expires_at - utcnow()).days
        text += (
            f"✅ <b>Подписка активна</b>\n"
            f"📅 До: {sub.expires_at.strftime('%d.%m.%Y')}\n"
            f"⏳ Осталось: {remaining} дн."
        )
    else:
        text += "❌ Нет активной подписки"

    buttons = []
    if sub:
        buttons.append([InlineKeyboardButton(text="➕ Продлить", callback_data=f"usr_extend:{user.tg_id}")])
        buttons.append([InlineKeyboardButton(text="🚫 Отозвать", callback_data=f"usr_revoke:{user.tg_id}")])
    
    ban_text = "✅ Разбанить" if user.is_banned else "🔴 Забанить"
    buttons.append([InlineKeyboardButton(text=ban_text, callback_data=f"usr_ban_toggle:{user.tg_id}")])
    buttons.append([InlineKeyboardButton(text="🔄 Обновить", callback_data=f"usr_refresh:{user.tg_id}")])

    return text, InlineKeyboardMarkup(inline_keyboard=buttons)


@router.message(AdminStates.waiting_search_user, F.text & ~F.text.startswith("/"))
async def search_user_process(message: Message, state: FSMContext, session: AsyncSession):
    if not is_admin(message.from_user.id):
        return
    
    tg_id = validate_telegram_id(message.text)
    if not tg_id:
        await message.answer("❌ Неверный ID.")
        return

    result = await session.execute(select(User).where(User.tg_id == tg_id))
    user = result.scalar_one_or_none()
    if not user:
        await message.answer("❌ Не найден.")
        return

    await state.clear()
    text, kb = await _render_user_card(session, user)
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data.startswith("usr_refresh:"))
async def user_refresh(callback: CallbackQuery, session: AsyncSession):
    if not is_admin(callback.from_user.id): return
    tg_id = int(callback.data.split(":")[1])
    user = (await session.execute(select(User).where(User.tg_id == tg_id))).scalar_one_or_none()
    if user:
        text, kb = await _render_user_card(session, user)
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer("🔄")


@router.callback_query(F.data.startswith("usr_ban_toggle:"))
async def user_ban_toggle(callback: CallbackQuery, session: AsyncSession):
    if not is_admin(callback.from_user.id): return
    tg_id = int(callback.data.split(":")[1])
    user = (await session.execute(select(User).where(User.tg_id == tg_id))).scalar_one_or_none()
    if user:
        user.is_banned = not user.is_banned
        await session.commit()
        text, kb = await _render_user_card(session, user)
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer("Done")


@router.callback_query(F.data.startswith("usr_revoke:"))
async def user_revoke_sub(callback: CallbackQuery, session: AsyncSession):
    if not is_admin(callback.from_user.id): return
    tg_id = int(callback.data.split(":")[1])
    user = (await session.execute(select(User).where(User.tg_id == tg_id))).scalar_one_or_none()
    if user:
        subs = (await session.execute(select(Subscription).where(Subscription.user_id == user.id, Subscription.is_active == True))).scalars().all()
        for s in subs:
            await release_keys_to_pool(session, s.whitelist_key_id, s.regular_key_id)
            s.is_active = False
        await session.commit()
        text, kb = await _render_user_card(session, user)
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer("🚫 Отозвано")


@router.callback_query(F.data.startswith("usr_extend:"))
async def user_extend_sub(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id): return
    tg_id = int(callback.data.split(":")[1])
    await state.set_state(AdminStates.waiting_extend_days)
    await state.update_data(extend_tg_id=tg_id)
    await callback.message.answer("➕ Сколько дней добавить?")
    await callback.answer()


@router.message(AdminStates.waiting_extend_days, F.text.isdigit())
async def user_extend_process(message: Message, state: FSMContext, session: AsyncSession):
    if not is_admin(message.from_user.id): return
    data = await state.get_data()
    tg_id = data.get("extend_tg_id")
    days = int(message.text)
    
    user = (await session.execute(select(User).where(User.tg_id == tg_id))).scalar_one_or_none()
    if user:
        sub = (await session.execute(select(Subscription).where(Subscription.user_id == user.id, Subscription.is_active == True).limit(1))).scalar_one_or_none()
        if sub:
            sub.expires_at += timedelta(days=days)
            await session.commit()
            await message.answer(f"✅ Продлено на {days} дн.")
    await state.clear()
