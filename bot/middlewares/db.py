import logging
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.database import async_session
from bot.db.models import User
from bot.utils.security import message_limiter

logger = logging.getLogger(__name__)


class DbSessionMiddleware(BaseMiddleware):
    """Injects an async DB session into handler data."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        async with async_session() as session:
            data["session"] = session
            try:
                return await handler(event, data)
            except Exception as e:
                logger.error(f"Handler error: {e}", exc_info=True)
                raise


class UserMiddleware(BaseMiddleware):
    """Ensures user exists in DB, injects into handler data, updates stale info."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        session: AsyncSession = data.get("session")
        tg_user = data.get("event_from_user") or getattr(event, "from_user", None)

        if session and tg_user:
            # Global anti-flood: skip if user is spamming (admins exempt)
            from bot.config import config as _cfg
            if tg_user.id not in _cfg.admin_ids and not message_limiter.is_allowed(tg_user.id):
                return  # silently drop

            result = await session.execute(
                select(User).where(User.tg_id == tg_user.id)
            )
            user = result.scalar_one_or_none()

            if user is None:
                user = User(
                    tg_id=tg_user.id,
                    username=tg_user.username,
                    full_name=tg_user.full_name,
                )
                session.add(user)
                await session.commit()
                await session.refresh(user)
            else:
                # Update stale user info (username / name changes)
                changed = False
                if user.username != tg_user.username:
                    user.username = tg_user.username
                    changed = True
                if user.full_name != tg_user.full_name:
                    user.full_name = tg_user.full_name
                    changed = True
                if changed:
                    await session.commit()

            # Block banned users
            if user.is_banned:
                return  # silently drop all messages from banned users

            data["db_user"] = user

        return await handler(event, data)
