"""Shared fixtures for all tests."""
import asyncio
import pytest
import pytest_asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from bot.db.models import Base, User, VlessKey, KeyType, Payment, PaymentStatus, Subscription, PlanType


# ── Engine & Session ──────────────────────────────────────────────────


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture()
async def engine():
    eng = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await eng.dispose()


@pytest_asyncio.fixture()
async def session(engine):
    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as sess:
        yield sess


# ── Helper factories ──────────────────────────────────────────────────


@pytest_asyncio.fixture()
async def make_user(session):
    """Factory: creates a User in DB."""
    _counter = 0

    async def _make(tg_id: int = None, username: str = "testuser", referrer_id: int = None):
        nonlocal _counter
        _counter += 1
        if tg_id is None:
            tg_id = 100000 + _counter
        user = User(
            tg_id=tg_id,
            username=username,
            full_name=f"Test User {_counter}",
            referrer_id=referrer_id,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user

    return _make


@pytest_asyncio.fixture()
async def make_keys(session):
    """Factory: adds a WL+REG key pair to the pool."""
    import uuid

    async def _make(n: int = 1):
        for _ in range(n):
            uid = uuid.uuid4().hex[:12]
            session.add(VlessKey(key_type=KeyType.WHITELIST, vless_link=f"vless://wl-{uid}"))
            session.add(VlessKey(key_type=KeyType.REGULAR, vless_link=f"vless://reg-{uid}"))
        await session.commit()

    return _make


@pytest.fixture()
def mock_bot():
    """Creates a mocked aiogram Bot."""
    bot = AsyncMock()
    bot.send_message = AsyncMock()
    bot.send_photo = AsyncMock()
    bot.delete_message = AsyncMock()
    bot.get_me = AsyncMock(return_value=MagicMock(username="VSXbot_bot"))
    return bot
