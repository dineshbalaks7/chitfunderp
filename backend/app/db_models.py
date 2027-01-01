"""Normalized SQLAlchemy 2.x ORM models for Sivalingam Chit Funds ERP (17 tables).

All tenant-owned records carry `organization_id`.
All monetary values use `Numeric(14, 2)` and Python `Decimal` — never floats.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class OrganizationSettings(Base):
    __tablename__ = "organization_settings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    brand_display_name: Mapped[str] = mapped_column(String(160), nullable=False, default="Sivalingam Chit Funds")
    currency_code: Mapped[str] = mapped_column(String(10), nullable=False, default="INR")
    allow_agent_backdated_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    transcript_retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    retain_raw_audio: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    require_membership_allocation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)  # "admin", "agent"
    description: Mapped[str] = mapped_column(String(200), nullable=False, default="")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("organization_id", "email", name="uq_users_org_email"),
        Index("ix_users_org_active", "organization_id", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("roles.id"), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    role: Mapped[Role] = relationship("Role", lazy="joined")
    organization: Mapped[Organization] = relationship("Organization", lazy="joined")


class Store(Base):
    __tablename__ = "stores"
    __table_args__ = (
        UniqueConstraint("organization_id", "store_code", name="uq_stores_org_code"),
        Index("ix_stores_org_active", "organization_id", "is_active"),
        Index("ix_stores_org_section", "organization_id", "section"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    store_code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    section: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)  # e.g. A, B, C, அ, ஆ, இ
    owner_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    mobile_number: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    collection_frequency: Mapped[str] = mapped_column(String(30), nullable=False, default="daily")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    aliases: Mapped[list[StoreAlias]] = relationship(
        "StoreAlias", back_populates="store", cascade="all, delete-orphan", lazy="selectin"
    )
    assignments: Mapped[list[StoreAssignment]] = relationship(
        "StoreAssignment", back_populates="store", cascade="all, delete-orphan", lazy="selectin"
    )


class StoreAlias(Base):
    __tablename__ = "store_aliases"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "store_id", "normalized_alias", name="uq_store_aliases_org_store_norm"
        ),
        Index("ix_store_aliases_org_store", "organization_id", "store_id"),
        Index("ix_store_aliases_org_norm", "organization_id", "normalized_alias"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("stores.id", ondelete="CASCADE"), nullable=False
    )
    alias: Mapped[str] = mapped_column(String(120), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(120), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="auto")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    store: Mapped[Store] = relationship("Store", back_populates="aliases")


class StoreAssignment(Base):
    __tablename__ = "store_assignments"
    __table_args__ = (
        UniqueConstraint("organization_id", "store_id", "agent_id", name="uq_assignment_org_store_agent"),
        Index("ix_store_assignments_org_agent", "organization_id", "agent_id", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("stores.id", ondelete="CASCADE"), nullable=False
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    store: Mapped[Store] = relationship("Store", back_populates="assignments")
    agent: Mapped[User] = relationship("User", lazy="joined")


class ChitPlan(Base):
    __tablename__ = "chit_plans"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_chit_plans_org_name"),
        CheckConstraint("chit_value > 0", name="ck_chit_plan_value_pos"),
        CheckConstraint("installment_amount > 0", name="ck_chit_plan_installment_pos"),
        CheckConstraint("duration_count > 0", name="ck_chit_plan_duration_pos"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    chit_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    installment_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    non_prized_monthly_due: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    prized_monthly_due: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    maturity_payout_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    early_withdrawal_total_payable: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    interest_rate: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    collection_frequency: Mapped[str] = mapped_column(String(30), nullable=False, default="daily")
    duration_count: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ChitMembership(Base):
    __tablename__ = "chit_memberships"
    __table_args__ = (
        Index("ix_memberships_org_store", "organization_id", "store_id", "status"),
        Index("ix_memberships_org_plan", "organization_id", "chit_plan_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chit_plan_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("chit_plans.id", ondelete="RESTRICT"), nullable=False
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    member_label: Mapped[str] = mapped_column(String(120), nullable=False, default="Primary")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")  # active/completed/cancelled
    has_withdrawn: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    withdrawn_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    withdrawn_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    monthly_due_override: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    is_default_for_store: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    joined_at: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    chit_plan: Mapped[ChitPlan] = relationship("ChitPlan", lazy="joined")
    store: Mapped[Store] = relationship("Store", lazy="joined")


class InstallmentSchedule(Base):
    __tablename__ = "installment_schedules"
    __table_args__ = (
        UniqueConstraint("membership_id", "installment_no", name="uq_schedule_member_no"),
        Index("ix_schedule_org_due", "organization_id", "due_date", "status"),
        CheckConstraint("expected_amount > 0", name="ck_schedule_expected_pos"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    membership_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("chit_memberships.id", ondelete="CASCADE"), nullable=False
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    installment_no: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # pending/partial/paid
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CollectionSession(Base):
    __tablename__ = "collection_sessions"
    __table_args__ = (
        UniqueConstraint("organization_id", "idempotency_key", name="uq_coll_session_idemp"),
        Index("ix_coll_sessions_org_date", "organization_id", "collection_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="voice")  # voice/manual
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    collection_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="confirmed")  # open/confirmed
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    entry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Collection(Base):
    __tablename__ = "collections"
    __table_args__ = (
        UniqueConstraint("organization_id", "client_transaction_id", name="uq_collections_org_client_tx"),
        Index("ix_collections_org_date", "organization_id", "collection_date"),
        Index("ix_collections_org_store", "organization_id", "store_id", "collection_date"),
        Index("ix_collections_org_agent", "organization_id", "agent_id", "collection_date"),
        CheckConstraint("amount > 0", name="ck_collections_amount_pos"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("collection_sessions.id", ondelete="SET NULL"), nullable=True
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    membership_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("chit_memberships.id", ondelete="RESTRICT"), nullable=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    client_transaction_id: Mapped[str] = mapped_column(String(120), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False, default="cash")  # cash/upi/bank
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")  # manual/voice
    collection_date: Mapped[date] = mapped_column(Date, nullable=False)
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="confirmed")  # confirmed/reversed
    replaces_collection_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("collections.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    store: Mapped[Store] = relationship("Store", lazy="joined")
    agent: Mapped[User] = relationship("User", lazy="joined")
    membership: Mapped[Optional[ChitMembership]] = relationship("ChitMembership", lazy="joined")


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        Index("ix_ledger_org_store_date", "organization_id", "store_id", "entry_date"),
        Index("ix_ledger_org_membership", "organization_id", "membership_id"),
        CheckConstraint("amount > 0", name="ck_ledger_amount_pos"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    membership_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("chit_memberships.id", ondelete="RESTRICT"), nullable=True
    )
    collection_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("collections.id", ondelete="RESTRICT"), nullable=True
    )
    schedule_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("installment_schedules.id", ondelete="SET NULL"), nullable=True
    )
    entry_type: Mapped[str] = mapped_column(
        String(40), nullable=False
    )  # expected_installment | collection_payment | reversal | replacement_payment
    direction: Mapped[str] = mapped_column(String(10), nullable=False)  # debit | credit
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class TransactionReversal(Base):
    __tablename__ = "transaction_reversals"
    __table_args__ = (
        UniqueConstraint("original_collection_id", name="uq_reversal_original_collection"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    original_collection_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("collections.id", ondelete="RESTRICT"), nullable=False
    )
    replacement_collection_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("collections.id", ondelete="RESTRICT"), nullable=True
    )
    reversed_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    approved_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CorrectionRequest(Base):
    __tablename__ = "correction_requests"
    __table_args__ = (
        Index("ix_corrections_org_status", "organization_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    collection_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("collections.id", ondelete="RESTRICT"), nullable=False
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    request_type: Mapped[str] = mapped_column(String(30), nullable=False, default="correct")  # correct | reverse
    proposed_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    proposed_store_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("stores.id", ondelete="RESTRICT"), nullable=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # pending/approved/rejected
    review_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class VoiceTranscript(Base):
    __tablename__ = "voice_transcripts"
    __table_args__ = (
        Index("ix_transcripts_org_session", "organization_id", "session_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("collection_sessions.id", ondelete="CASCADE"), nullable=False
    )
    transcript_text: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="sarvam")
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_org_created", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    details: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
