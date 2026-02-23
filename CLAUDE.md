# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Python Telegram bot for selling VPN (VLESS proxy) subscriptions. Built with **aiogram 3.15** (async Telegram framework), **SQLAlchemy 2.0 async** ORM, and **asyncpg** (PostgreSQL in production) or SQLite (local dev).

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the bot
python -m bot.main

# Run tests
pytest tests/

# Run a single test file
pytest tests/test_payment.py -v

# Docker (production)
docker-compose up -d --build
```

No lint/format tooling is configured.

## Architecture

**Entry point:** `bot/main.py` — creates Bot + Dispatcher, registers middlewares and routers, runs background tasks.

**Background tasks** (run forever in `asyncio.gather`):
- `subscription_expiry_task` (every 5 min) — deactivates expired subs, sends reminders at -3d/-1d
- `low_pool_alert_task` (every 10 min) — alerts admins when VLESS key pool < 5
- `message_cleanup_task` (every 5 sec) — deletes messages scheduled for auto-deletion

**Middleware chain** (applied to all updates):
1. `DbSessionMiddleware` — injects async SQLAlchemy session into handler data
2. `UserMiddleware` — auto-upserts User record, enforces rate limits, checks bans

**Routers / handlers** (`bot/handlers/`):
- `start.py` — `/start`, referral deep links, menu navigation
- `buy.py` — purchase flow with FSM state `waiting_receipt` (user sends payment screenshot)
- `profile.py` — show active subscription, VLESS keys, referral link
- `admin.py` — admin panel: payment review, bulk key upload, stats, user management
- `support.py` — relay user messages to admins

**Services** (`bot/services/`) — pure business logic, no Telegram code:
- `payment.py` — create/confirm/reject payments, referral bonus
- `subscription.py` — activate/extend subscriptions
- `vless.py` — key pool: add, assign, release, orphan cleanup

**Data models** (`bot/db/models.py`):
- `User` — Telegram user, tracks `trial_used`, `is_banned`, `referrer_id`
- `Subscription` — links to two `VlessKey` records (one WHITELIST + one REGULAR)
- `VlessKey` — proxy link in pool; `is_used=True` when assigned
- `Payment` — screenshot-based payment; status PENDING/CONFIRMED/REJECTED
- `ScheduledDeletion` — messages queued for auto-deletion

## Configuration

All config is read from `.env` via `bot/config.py` (`Config` dataclass). Key vars:
- `BOT_TOKEN` — Telegram bot token
- `DATABASE_URL` — SQLite for local (`sqlite+aiosqlite:///...`), PostgreSQL for prod (`postgresql+asyncpg://...`)
- `ADMIN_IDS` — comma-separated Telegram user IDs
- `CARD_NUMBER` — payment card shown to users
- `SUBSCRIPTION_PRICE` — price in rubles

Hardcoded constants in `bot/config.py`: `paid_days=30`, `trial_days=3`, `renewal_discount_percent=10`, `referral_bonus_days=0` (referral disabled in MVP).

## Testing

Tests use `pytest-asyncio` with in-memory SQLite. Fixtures in `tests/conftest.py`:
- `engine` / `session` — in-memory async SQLite DB per test
- `make_user(session)` — factory for User records
- `make_keys(session)` — factory for VlessKey pool entries
- `mock_bot` — `AsyncMock` of the aiogram Bot

Each service has a dedicated test file (`test_payment.py`, `test_subscription.py`, `test_vless.py`, `test_security.py`, `test_models.py`).

## Business Logic Notes

- Each subscription gets **two keys**: WHITELIST (fast, limited GB) + REGULAR (unlimited proxy)
- Payment flow: user sends card screenshot → admin reviews via inline buttons → confirm assigns keys automatically
- Trial: 3 days free, one per user, requires no payment
- Renewal: 10% discount, extends existing active subscription (does not create a new record)
