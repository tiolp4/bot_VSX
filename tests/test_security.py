"""Tests for security utilities: rate limiter & validation."""
import time
import pytest

from bot.utils.security import RateLimiter, validate_vless_link, validate_telegram_id


# ── Rate Limiter ──────────────────────────────────────────────────────


def test_rate_limiter_allows_under_limit():
    rl = RateLimiter(max_calls=3, period_seconds=60)
    assert rl.is_allowed(1) is True
    assert rl.is_allowed(1) is True
    assert rl.is_allowed(1) is True


def test_rate_limiter_blocks_over_limit():
    rl = RateLimiter(max_calls=2, period_seconds=60)
    assert rl.is_allowed(1) is True
    assert rl.is_allowed(1) is True
    assert rl.is_allowed(1) is False  # 3rd call blocked


def test_rate_limiter_per_user():
    rl = RateLimiter(max_calls=1, period_seconds=60)
    assert rl.is_allowed(1) is True
    assert rl.is_allowed(2) is True  # different user
    assert rl.is_allowed(1) is False  # user 1 blocked


def test_rate_limiter_remaining_seconds():
    rl = RateLimiter(max_calls=1, period_seconds=10)
    assert rl.remaining_seconds(999) == 0  # no calls yet
    rl.is_allowed(999)
    remaining = rl.remaining_seconds(999)
    assert 0 < remaining <= 10


# ── Validation ────────────────────────────────────────────────────────


def test_validate_vless_link_valid():
    assert validate_vless_link("vless://abc123def456@server.com:443?type=tcp") is True


def test_validate_vless_link_invalid_prefix():
    assert validate_vless_link("http://example.com") is False
    assert validate_vless_link("ss://something") is False


def test_validate_vless_link_empty():
    assert validate_vless_link("") is False
    assert validate_vless_link("   ") is False


def test_validate_vless_link_too_short():
    assert validate_vless_link("vless://a") is False


def test_validate_vless_link_too_long():
    assert validate_vless_link("vless://" + "a" * 2000) is False


def test_validate_telegram_id_valid():
    assert validate_telegram_id("123456789") == 123456789
    assert validate_telegram_id("  7842574692  ") == 7842574692


def test_validate_telegram_id_invalid():
    assert validate_telegram_id("abc") is None
    assert validate_telegram_id("-1") is None
    assert validate_telegram_id("0") is None
    assert validate_telegram_id("") is None


def test_validate_telegram_id_too_large():
    assert validate_telegram_id("9999999999999999") is None
