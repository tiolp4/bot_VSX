from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.database import engine
from bot.db.models import VlessKey, KeyType, Subscription
from bot.utils.time import utcnow


async def add_keys(session: AsyncSession, keys: list[str], key_type: KeyType) -> int:
    """Add VLESS keys to the pool. Returns count of added keys."""
    added = 0
    for link in keys:
        link = link.strip()
        if not link:
            continue
        existing = await session.execute(
            select(VlessKey).where(VlessKey.vless_link == link)
        )
        if existing.scalar_one_or_none() is not None:
            continue
        key = VlessKey(key_type=key_type, vless_link=link)
        session.add(key)
        added += 1
    await session.commit()
    return added


async def assign_keys(session: AsyncSession, user_id: int) -> tuple[VlessKey | None, VlessKey | None]:
    """Assign a pair (whitelist + regular) of keys from the pool to a user.
    Returns (whitelist_key, regular_key) or (None, None) if not enough keys.
    Uses SELECT ... FOR UPDATE on PostgreSQL to prevent race conditions.
    """
    use_lock = engine.dialect.name != "sqlite"

    wl_query = (
        select(VlessKey)
        .where(VlessKey.key_type == KeyType.WHITELIST, VlessKey.is_used == False)
        .limit(1)
    )
    reg_query = (
        select(VlessKey)
        .where(VlessKey.key_type == KeyType.REGULAR, VlessKey.is_used == False)
        .limit(1)
    )

    if use_lock:
        wl_query = wl_query.with_for_update()
        reg_query = reg_query.with_for_update()

    wl_result = await session.execute(wl_query)
    wl_key = wl_result.scalar_one_or_none()

    reg_result = await session.execute(reg_query)
    reg_key = reg_result.scalar_one_or_none()

    if wl_key is None or reg_key is None:
        return None, None

    now = utcnow()
    wl_key.is_used = True
    wl_key.assigned_to = user_id
    wl_key.assigned_at = now

    reg_key.is_used = True
    reg_key.assigned_to = user_id
    reg_key.assigned_at = now

    await session.commit()
    return wl_key, reg_key


async def release_keys_to_pool(
    session: AsyncSession,
    whitelist_key_id: int | None,
    regular_key_id: int | None,
) -> int:
    """
    Освобождает ключи подписки обратно в пул (становятся доступны для других юзеров).
    Возвращает количество возвращённых ключей (0–2).
    """
    released = 0
    for key_id in (whitelist_key_id, regular_key_id):
        if key_id is None:
            continue
        result = await session.execute(select(VlessKey).where(VlessKey.id == key_id))
        key = result.scalar_one_or_none()
        if key and key.is_used:
            key.is_used = False
            key.assigned_to = None
            key.assigned_at = None
            released += 1
    return released



async def get_pool_stats(session: AsyncSession) -> dict:
    """Get stats about the key pool."""
    wl_free = await session.scalar(
        select(func.count()).select_from(VlessKey).where(
            VlessKey.key_type == KeyType.WHITELIST, VlessKey.is_used == False
        )
    )
    wl_total = await session.scalar(
        select(func.count()).select_from(VlessKey).where(
            VlessKey.key_type == KeyType.WHITELIST
        )
    )
    reg_free = await session.scalar(
        select(func.count()).select_from(VlessKey).where(
            VlessKey.key_type == KeyType.REGULAR, VlessKey.is_used == False
        )
    )
    reg_total = await session.scalar(
        select(func.count()).select_from(VlessKey).where(
            VlessKey.key_type == KeyType.REGULAR
        )
    )
    return {
        "whitelist_free": wl_free or 0,
        "whitelist_total": wl_total or 0,
        "regular_free": reg_free or 0,
        "regular_total": reg_total or 0,
    }
