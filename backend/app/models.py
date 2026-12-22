from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class StaffUser(Base):
    __tablename__ = "staff_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # manager | groundsman
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class StaffSession(Base):
    __tablename__ = "staff_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("staff_users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped[StaffUser] = relationship("StaffUser")


class PitchUnit(Base):
    __tablename__ = "pitch_units"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)  # A, B, C, D, K1, K2
    label: Mapped[str] = mapped_column(String(60), nullable=False)
    group_name: Mapped[str] = mapped_column(String(20), nullable=False)  # turf | covered
    floodlight_bank: Mapped[str] = mapped_column(String(20), nullable=False)  # north | south | covered
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)  # open | wet | maintenance
    status_note: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    net_reset_done: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True)


class FloodlightBank(Base):
    __tablename__ = "floodlight_banks"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)  # north | south | covered
    label: Mapped[str] = mapped_column(String(60), nullable=False)
    is_on: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    total_minutes_today: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    turned_on_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True)


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        Index("ix_bookings_date_slot", "booking_date", "slot_hour"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(12), unique=True, nullable=False, index=True)
    booking_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)  # YYYY-MM-DD
    slot_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    layout_code: Mapped[str] = mapped_column(String(8), nullable=False)
    format_label: Mapped[str] = mapped_column(String(16), nullable=False)  # 5v5 | 7v7 | 11v11 | Court
    team_name: Mapped[str] = mapped_column(String(80), nullable=False)
    captain_name: Mapped[str] = mapped_column(String(80), nullable=False)
    captain_phone: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    price_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    # confirmed | checked_in | playing | completed | no_show | released | cancelled
    status: Mapped[str] = mapped_column(String(20), default="confirmed", nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(20), default="captain", nullable=False)  # captain | walk_in | standby | extension
    notes: Mapped[str] = mapped_column(String(280), default="", nullable=False)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    locks: Mapped[list["ZoneLock"]] = relationship("ZoneLock", back_populates="booking", cascade="all, delete-orphan")


class ZoneLock(Base):
    """Atomic occupancy guard preventing overlapping turf/court double-bookings."""

    __tablename__ = "zone_locks"
    __table_args__ = (
        UniqueConstraint("booking_date", "slot_hour", "unit_code", name="uq_zone_lock_date_slot_unit"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_date: Mapped[str] = mapped_column(String(10), nullable=False)
    slot_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_code: Mapped[str] = mapped_column(ForeignKey("pitch_units.code", ondelete="RESTRICT"), nullable=False)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True)

    booking: Mapped[Booking] = relationship("Booking", back_populates="locks")


class StandbyOffer(Base):
    __tablename__ = "standby_offers"
    __table_args__ = (
        Index("ix_standby_offers_date_status", "booking_date", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_date: Mapped[str] = mapped_column(String(10), nullable=False)
    slot_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    layout_code: Mapped[str] = mapped_column(String(8), nullable=False)
    released_from_booking_id: Mapped[int | None] = mapped_column(
        ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)  # open | claimed | expired
    claimed_by_booking_id: Mapped[int | None] = mapped_column(
        ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class StandbyEntry(Base):
    __tablename__ = "standby_entries"
    __table_args__ = (
        Index("ix_standby_entries_date_slot", "booking_date", "slot_hour", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    booking_date: Mapped[str] = mapped_column(String(10), nullable=False)
    slot_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    layout_code: Mapped[str] = mapped_column(String(8), nullable=False)
    team_name: Mapped[str] = mapped_column(String(80), nullable=False)
    captain_name: Mapped[str] = mapped_column(String(80), nullable=False)
    captain_phone: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="waiting", nullable=False)  # waiting | claimed | left
    claimed_booking_id: Mapped[int | None] = mapped_column(
        ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ExtensionRequest(Base):
    __tablename__ = "extension_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_slot_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)  # pending | approved | denied
    reason: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    resolved_by_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    booking: Mapped[Booking] = relationship("Booking")


class FieldIncident(Base):
    __tablename__ = "field_incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    unit_code: Mapped[str | None] = mapped_column(ForeignKey("pitch_units.code", ondelete="SET NULL"), nullable=True)
    category: Mapped[str] = mapped_column(String(24), nullable=False)  # rain | net | light | surface | gear | other
    note: Mapped[str] = mapped_column(String(300), nullable=False)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_label: Mapped[str] = mapped_column(String(80), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
