"""Timezone helpers for consistent datetime handling."""
from datetime import datetime, timezone


def utcnow() -> datetime:
    """Return current UTC time as a naive datetime (no tzinfo).

    This avoids the deprecated datetime.utcnow() while staying
    compatible with SQLite which stores naive datetimes.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)
