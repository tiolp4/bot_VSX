"""Tests for VLESS key management service."""
import pytest
from sqlalchemy import select

from bot.db.models import VlessKey, KeyType
from bot.services.vless import add_keys, assign_keys


@pytest.mark.asyncio
async def test_add_keys_basic(session):
    """Adding keys increases pool count."""
    count = await add_keys(session, ["vless://key1", "vless://key2"], KeyType.WHITELIST)
    assert count == 2

    result = await session.execute(select(VlessKey))
    all_keys = result.scalars().all()
    assert len(all_keys) == 2
    assert all(k.key_type == KeyType.WHITELIST for k in all_keys)
    assert all(k.is_used is False for k in all_keys)


@pytest.mark.asyncio
async def test_add_keys_skip_duplicates(session):
    """Duplicate links are ignored."""
    await add_keys(session, ["vless://dup1"], KeyType.WHITELIST)
    count = await add_keys(session, ["vless://dup1", "vless://new1"], KeyType.WHITELIST)
    assert count == 1  # only new1 added


@pytest.mark.asyncio
async def test_add_keys_skip_empty(session):
    """Empty strings are skipped."""
    count = await add_keys(session, ["", "  ", "vless://real"], KeyType.REGULAR)
    assert count == 1


@pytest.mark.asyncio
async def test_assign_keys_success(session, make_user, make_keys):
    """Assigns one WL + one REG key to user."""
    await make_keys(1)
    user = await make_user()

    wl, reg = await assign_keys(session, user.id)
    assert wl is not None
    assert reg is not None
    assert wl.key_type == KeyType.WHITELIST
    assert reg.key_type == KeyType.REGULAR
    assert wl.is_used is True
    assert reg.is_used is True
    assert wl.assigned_to == user.id
    assert reg.assigned_to == user.id


@pytest.mark.asyncio
async def test_assign_keys_no_keys_available(session, make_user):
    """Returns None when pool is empty."""
    user = await make_user()
    wl, reg = await assign_keys(session, user.id)
    assert wl is None
    assert reg is None


@pytest.mark.asyncio
async def test_assign_keys_only_wl_available(session, make_user):
    """Returns None if only one type available (need both)."""
    await add_keys(session, ["vless://only-wl"], KeyType.WHITELIST)
    user = await make_user()

    wl, reg = await assign_keys(session, user.id)
    assert wl is None
    assert reg is None


@pytest.mark.asyncio
async def test_assign_keys_exhaustion(session, make_user, make_keys):
    """Second user gets None after first takes all keys."""
    await make_keys(1)  # only 1 pair
    user1 = await make_user(tg_id=1001)
    user2 = await make_user(tg_id=1002)

    wl1, reg1 = await assign_keys(session, user1.id)
    assert wl1 is not None

    wl2, reg2 = await assign_keys(session, user2.id)
    assert wl2 is None
    assert reg2 is None
