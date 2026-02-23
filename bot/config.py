"""
Конфигурация:
- .env: BOT_TOKEN, DATABASE_URL, ADMIN_IDS, CARD_NUMBER, SUBSCRIPTION_PRICE
- Все настройки берутся строго из .env для надежности (MVP)
- Остальное — константы (paid_days, trial_days и т.д.)
"""
import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Config:
    # Из .env (обязательно)
    bot_token: str = field(default_factory=lambda: os.getenv("BOT_TOKEN", ""))
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", "postgresql+asyncpg://vpnbot:vpnbot@db:5432/vpnbot"
        )
    )
    admin_ids: list[int] = field(default_factory=list)

    # Из .env, можно менять через админку (сохраняется в БД)
    card_number: str = field(
        default_factory=lambda: os.getenv("CARD_NUMBER", "0000000000000000")
    )
    subscription_price: int = field(
        default_factory=lambda: int(os.getenv("SUBSCRIPTION_PRICE", "150"))
    )

    # Константы тарифов (редко меняются)
    paid_days: int = 30
    paid_whitelist_gb: int = 45  # только для отображения
    trial_days: int = 3
    trial_whitelist_gb: int = 5  # только для отображения
    referral_bonus_days: int = 14
    renewal_discount_percent: int = 10

    def __post_init__(self):
        raw = os.getenv("ADMIN_IDS", "")
        if raw:
            self.admin_ids = [int(x.strip()) for x in raw.split(",") if x.strip()]


config = Config()
