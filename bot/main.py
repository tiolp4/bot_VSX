import asyncio
import logging
import sys
import time
from datetime import timedelta

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select, func

from bot.config import config
from bot.db.database import engine, async_session
from bot.db.models import Base, User, Subscription, VlessKey, KeyType, ScheduledDeletion
from bot.handlers import start, buy, profile, admin, support
from bot.middlewares.db import DbSessionMiddleware, UserMiddleware
from bot.services.vless import release_keys_to_pool
from bot.utils.time import utcnow


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

# Track last low-pool alert time to avoid spam
_last_pool_alert: float = 0


async def on_startup(bot: Bot):
    """Create tables on startup."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables created/verified")

    for admin_id in config.admin_ids:
        try:
            await bot.send_message(admin_id, "🟢 <b>Бот запущен и готов к работе!</b>", parse_mode="HTML")
        except Exception:
            pass


async def subscription_expiry_task(bot: Bot):
    """Background task: deactivate expired subs + notify users about expiring subs."""
    while True:
        await asyncio.sleep(300)  # 5 minutes
        try:
            async with async_session() as session:
                now = utcnow()

                # 1) Deactivate expired subscriptions
                expired = await session.execute(
                    select(Subscription).where(
                        Subscription.is_active == True,
                        Subscription.expires_at <= now,
                    )
                )
                expired_subs = expired.scalars().all()
                for sub in expired_subs:
                    await release_keys_to_pool(session, sub.whitelist_key_id, sub.regular_key_id)
                    sub.is_active = False
                if expired_subs:
                    await session.commit()
                    logger.info(f"Deactivated {len(expired_subs)} expired subscriptions")

                # 2) Notify users (3 days and 1 day before)
                for days_left in [3, 1]:
                    threshold = now + timedelta(days=days_left)
                    lower_bound = now + timedelta(days=days_left - 1)

                    subs = await session.execute(
                        select(Subscription).where(
                            Subscription.is_active == True,
                            Subscription.expires_at <= threshold,
                            Subscription.expires_at > lower_bound,
                        )
                    )
                    for sub in subs.scalars().all():
                        # Check if already notified for this stage
                        if days_left == 3 and sub.notified_3d: continue
                        if days_left == 1 and sub.notified_1d: continue
                        
                        user = await session.get(User, sub.user_id)
                        if user:
                            discount = config.renewal_discount_percent
                            price = int(config.subscription_price * (100 - discount) / 100)
                            kb = InlineKeyboardMarkup(inline_keyboard=[
                                [InlineKeyboardButton(text=f"🎁 Продлить за {price}₽", callback_data="renew_discount")]
                            ])
                            try:
                                await bot.send_message(
                                    user.tg_id,
                                    f"⏰ <b>Подписка истекает!</b>\n\n"
                                    f"До конца осталось менее {days_left} дн.\n"
                                    f"Продлите сейчас со скидкой и сохраните свои ключи!",
                                    reply_markup=kb,
                                    parse_mode="HTML"
                                )
                                if days_left == 3: sub.notified_3d = True
                                else: sub.notified_1d = True
                            except Exception: pass
                await session.commit()
        except Exception as e:
            logger.error(f"Expiry task error: {e}")


async def low_pool_alert_task(bot: Bot):
    """Background task: alert admins when key pool is running low."""
    global _last_pool_alert
    LOW_THRESHOLD = 5
    ALERT_COOLDOWN = 3600

    while True:
        await asyncio.sleep(600)
        try:
            async with async_session() as session:
                wl_free = await session.scalar(select(func.count()).select_from(VlessKey).where(VlessKey.key_type == KeyType.WHITELIST, VlessKey.is_used == False)) or 0
                reg_free = await session.scalar(select(func.count()).select_from(VlessKey).where(VlessKey.key_type == KeyType.REGULAR, VlessKey.is_used == False)) or 0

                if wl_free < LOW_THRESHOLD or reg_free < LOW_THRESHOLD:
                    now = time.time()
                    if now - _last_pool_alert > ALERT_COOLDOWN:
                        _last_pool_alert = now
                        for admin_id in config.admin_ids:
                            try:
                                await bot.send_message(
                                    admin_id,
                                    f"⚠️ <b>ВНИМАНИЕ: Мало ключей!</b>\n\n"
                                    f"🔒 WL: {wl_free}\n"
                                    f"🌐 Прокси: {reg_free}",
                                    parse_mode="HTML"
                                )
                            except Exception: pass
        except Exception as e:
            logger.error(f"Pool alert task error: {e}")


async def message_cleanup_task(bot: Bot):
    """Background task: delete expired messages."""
    while True:
        await asyncio.sleep(5)
        try:
            async with async_session() as session:
                now = utcnow()
                result = await session.execute(select(ScheduledDeletion).where(ScheduledDeletion.delete_at <= now))
                tasks = result.scalars().all()
                for task in tasks:
                    try:
                        await bot.delete_message(chat_id=task.chat_id, message_id=task.message_id)
                    except Exception: pass
                    await session.delete(task)
                if tasks: await session.commit()
        except Exception as e:
            logger.error(f"Cleanup task error: {e}")


async def main():
    if not config.bot_token:
        logger.error("BOT_TOKEN is not set!")
        sys.exit(1)

    bot = Bot(token=config.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())

    dp.message.middleware(DbSessionMiddleware())
    dp.message.middleware(UserMiddleware())
    dp.callback_query.middleware(DbSessionMiddleware())
    dp.callback_query.middleware(UserMiddleware())

    dp.include_router(start.router)
    dp.include_router(buy.router)
    dp.include_router(profile.router)
    dp.include_router(admin.router)
    dp.include_router(support.router)

    async def on_startup_with_tasks(bot: Bot):
        await on_startup(bot)
        asyncio.create_task(subscription_expiry_task(bot))
        asyncio.create_task(low_pool_alert_task(bot))
        asyncio.create_task(message_cleanup_task(bot))

    dp.startup.register(on_startup_with_tasks)

    logger.info("Starting bot...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
