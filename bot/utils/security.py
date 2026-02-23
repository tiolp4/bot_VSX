"""Security utilities: rate limiting, input validation, Markdown escaping, logging."""

import logging
import time
from collections import defaultdict

logger = logging.getLogger("bot.security")

# ── Rate Limiter ───────────────────────────────────────────────────────


class RateLimiter:
    """In-memory per-user rate limiter."""

    def __init__(self, max_calls: int, period_seconds: int):
        self.max_calls = max_calls
        self.period = period_seconds
        self._calls: dict[int, list[float]] = defaultdict(list)

    def is_allowed(self, user_id: int) -> bool:
        now = time.time()
        calls = self._calls[user_id]
        # Remove expired entries
        self._calls[user_id] = [t for t in calls if now - t < self.period]
        if len(self._calls[user_id]) >= self.max_calls:
            return False
        self._calls[user_id].append(now)
        return True

    def remaining_seconds(self, user_id: int) -> int:
        if not self._calls[user_id]:
            return 0
        oldest = min(self._calls[user_id])
        return max(0, int(self.period - (time.time() - oldest)))


# Rate limiters (shared instances)
payment_limiter = RateLimiter(max_calls=3, period_seconds=300)  # 3 payments per 5 min
trial_limiter = RateLimiter(max_calls=1, period_seconds=86400)  # 1 trial per day
message_limiter = RateLimiter(max_calls=60, period_seconds=60)  # 60 msgs per minute


# ── Input Validation ───────────────────────────────────────────────────


def validate_vless_link(link: str) -> bool:
    """Check that a string looks like a valid VLESS link."""
    link = link.strip()
    if not link:
        return False
    if not link.startswith("vless://"):
        return False
    if len(link) < 20:
        return False
    if len(link) > 2000:
        return False
    return True


def validate_telegram_id(value: str) -> int | None:
    """Parse and validate a Telegram user ID. Новые аккаунты TG имеют ID > 10 млрд."""
    try:
        tg_id = int(value.strip())
        if tg_id <= 0 or tg_id > 999_999_999_999_999:
            return None
        return tg_id
    except (ValueError, TypeError):
        return None

