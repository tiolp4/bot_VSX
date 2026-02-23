import enum
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# ── Enums ──────────────────────────────────────────────────────────────


class PlanType(str, enum.Enum):
    TRIAL = "trial"
    PAID = "paid"


class KeyType(str, enum.Enum):
    WHITELIST = "whitelist"
    REGULAR = "regular"


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


# ── Models ─────────────────────────────────────────────────────────────


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    referrer_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # tg_id of who invited
    trial_used: Mapped[bool] = mapped_column(Boolean, default=False)
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False)
    referral_rewarded: Mapped[bool] = mapped_column(Boolean, default=False)  # bonus given to referrer
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )

    subscriptions: Mapped[list["Subscription"]] = relationship(
        back_populates="user", lazy="selectin"
    )
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="user", lazy="selectin"
    )


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False
    )
    plan_type: Mapped[PlanType] = mapped_column(
        Enum(PlanType, native_enum=False), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notified_3d: Mapped[bool] = mapped_column(Boolean, default=False)
    notified_1d: Mapped[bool] = mapped_column(Boolean, default=False)

    whitelist_key_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("vless_keys.id"), nullable=True
    )
    regular_key_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("vless_keys.id"), nullable=True
    )

    user: Mapped["User"] = relationship(back_populates="subscriptions")
    whitelist_key: Mapped["VlessKey | None"] = relationship(
        foreign_keys=[whitelist_key_id], lazy="selectin"
    )
    regular_key: Mapped["VlessKey | None"] = relationship(
        foreign_keys=[regular_key_id], lazy="selectin"
    )


class VlessKey(Base):
    __tablename__ = "vless_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key_type: Mapped[KeyType] = mapped_column(Enum(KeyType, native_enum=False), nullable=False)
    vless_link: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    is_used: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    assigned_to: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False
    )
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, native_enum=False), default=PaymentStatus.PENDING
    )
    screenshot_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped["User"] = relationship(back_populates="payments")




class ScheduledDeletion(Base):
    """Messages scheduled for auto-deletion."""
    __tablename__ = "scheduled_deletions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    delete_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

