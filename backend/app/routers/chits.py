"""Chit plan management, membership enrollment, and installment schedule endpoints."""

from __future__ import annotations

import calendar
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.database import get_db
from app.db_models import (
    ChitMembership,
    ChitPlan,
    Collection,
    InstallmentSchedule,
    LedgerEntry,
    Store,
    User,
)
from app.ledger import ZERO, to_money
from app.security import get_current_user, require_roles

router = APIRouter(prefix="/api/chits", tags=["chits"])


class CreatePlanRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    chit_value: Decimal = Field(gt=0)
    installment_amount: Decimal = Field(gt=0)
    non_prized_monthly_due: Decimal = Field(default=Decimal("0.00"), ge=0)
    prized_monthly_due: Decimal = Field(default=Decimal("0.00"), ge=0)
    maturity_payout_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    early_withdrawal_total_payable: Decimal = Field(default=Decimal("0.00"), ge=0)
    interest_rate: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)
    collection_frequency: str = "daily"  # daily | weekly | monthly
    duration_count: int = Field(gt=0, le=1000)
    start_date: date


class UpdatePlanRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    chit_value: Optional[Decimal] = Field(default=None, gt=0)
    installment_amount: Optional[Decimal] = Field(default=None, gt=0)
    non_prized_monthly_due: Optional[Decimal] = Field(default=None, ge=0)
    prized_monthly_due: Optional[Decimal] = Field(default=None, ge=0)
    maturity_payout_amount: Optional[Decimal] = Field(default=None, ge=0)
    early_withdrawal_total_payable: Optional[Decimal] = Field(default=None, ge=0)
    interest_rate: Optional[Decimal] = Field(default=None, ge=0, le=100)
    is_active: Optional[bool] = None


class UpdateMembershipRequest(BaseModel):
    has_withdrawn: Optional[bool] = None
    withdrawn_date: Optional[date] = None
    withdrawn_amount: Optional[Decimal] = Field(default=None, ge=0)
    monthly_due_override: Optional[Decimal] = Field(default=None, ge=0)
    status: Optional[str] = None
    is_default_for_store: Optional[bool] = None


def _month_bounds(month_str: Optional[str]) -> tuple[str, date, date]:
    today = date.today()
    if month_str and len(month_str) == 7 and month_str[4] == "-":
        try:
            year = int(month_str[:4])
            month = int(month_str[5:7])
            if 1 <= month <= 12:
                last_day = calendar.monthrange(year, month)[1]
                return f"{year:04d}-{month:02d}", date(year, month, 1), date(year, month, last_day)
        except ValueError:
            pass
    last_day = calendar.monthrange(today.year, today.month)[1]
    return f"{today.year:04d}-{today.month:02d}", date(today.year, today.month, 1), date(today.year, today.month, last_day)


class EnrollMemberRequest(BaseModel):
    store_id: uuid.UUID
    member_label: str = Field(default="Primary", max_length=120)
    is_default_for_store: bool = False
    joined_at: Optional[date] = None
    generate_installments: bool = True
    schedule_count: Optional[int] = Field(default=None, gt=0, le=365)


def _advance_date(start: date, frequency: str, index: int) -> date:
    if frequency == "weekly":
        return start + timedelta(days=7 * index)
    if frequency == "monthly":
        return start + timedelta(days=30 * index)
    return start + timedelta(days=index)


@router.get("/plans")
def list_plans(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    plans = db.scalars(
        select(ChitPlan)
        .where(ChitPlan.organization_id == current_user.organization_id)
        .order_by(ChitPlan.created_at.desc())
    ).all()
    if not plans:
        return {"plans": []}

    plan_ids = [p.id for p in plans]

    # Batch 1: Member counts per plan
    cnt_rows = db.execute(
        select(ChitMembership.chit_plan_id, func.count(ChitMembership.id))
        .where(
            ChitMembership.organization_id == current_user.organization_id,
            ChitMembership.chit_plan_id.in_(plan_ids),
        )
        .group_by(ChitMembership.chit_plan_id)
    ).all()
    member_counts = {pid: int(cnt) for pid, cnt in cnt_rows}

    # Batch 2: Ledger totals per plan in one query
    bal_rows = db.execute(
        select(
            ChitMembership.chit_plan_id,
            LedgerEntry.entry_type,
            LedgerEntry.direction,
            func.coalesce(func.sum(LedgerEntry.amount), 0),
        )
        .join(ChitMembership, LedgerEntry.membership_id == ChitMembership.id)
        .where(
            LedgerEntry.organization_id == current_user.organization_id,
            ChitMembership.chit_plan_id.in_(plan_ids),
        )
        .group_by(ChitMembership.chit_plan_id, LedgerEntry.entry_type, LedgerEntry.direction)
    ).all()

    bal_map: dict[uuid.UUID, dict[str, Decimal]] = {
        pid: {"debits": ZERO, "credits": ZERO, "expected": ZERO, "reversals": ZERO}
        for pid in plan_ids
    }
    for pid, entry_type, direction, raw_sum in bal_rows:
        amt = to_money(raw_sum)
        b = bal_map[pid]
        if direction == "debit":
            b["debits"] += amt
            if entry_type == "expected_installment":
                b["expected"] += amt
            elif entry_type == "reversal":
                b["reversals"] += amt
        else:
            b["credits"] += amt

    result = []
    for p in plans:
        b = bal_map[p.id]
        result.append(
            {
                "id": str(p.id),
                "name": p.name,
                "chit_value": str(p.chit_value),
                "installment_amount": str(p.installment_amount),
                "non_prized_monthly_due": str(to_money(p.non_prized_monthly_due or 0)),
                "prized_monthly_due": str(to_money(p.prized_monthly_due or 0)),
                "maturity_payout_amount": str(to_money(p.maturity_payout_amount or 0)),
                "early_withdrawal_total_payable": str(to_money(p.early_withdrawal_total_payable or 0)),
                "interest_rate": str(to_money(p.interest_rate or 0)),
                "collection_frequency": p.collection_frequency,
                "duration_count": p.duration_count,
                "start_date": p.start_date.isoformat(),
                "end_date": p.end_date.isoformat(),
                "is_active": p.is_active,
                "member_count": member_counts.get(p.id, 0),
                "expected_amount": str(b["expected"]),
                "collected_amount": str(b["credits"] - b["reversals"]),
                "remaining_amount": str(b["debits"] - b["credits"]),
            }
        )
    return {"plans": result}


@router.post("/plans", status_code=status.HTTP_201_CREATED)
def create_plan(
    body: CreatePlanRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    freq = body.collection_frequency.strip().lower()
    if freq not in {"daily", "weekly", "monthly"}:
        raise HTTPException(status_code=400, detail="Frequency must be daily, weekly, or monthly.")

    if db.scalar(
        select(ChitPlan).where(
            ChitPlan.organization_id == current_user.organization_id,
            ChitPlan.name == body.name.strip(),
        )
    ):
        raise HTTPException(status_code=409, detail="A chit plan with this name already exists.")

    end_date = _advance_date(body.start_date, freq, body.duration_count - 1)
    plan = ChitPlan(
        organization_id=current_user.organization_id,
        name=body.name.strip(),
        chit_value=to_money(body.chit_value),
        installment_amount=to_money(body.installment_amount),
        non_prized_monthly_due=to_money(body.non_prized_monthly_due),
        prized_monthly_due=to_money(body.prized_monthly_due),
        maturity_payout_amount=to_money(body.maturity_payout_amount),
        early_withdrawal_total_payable=to_money(body.early_withdrawal_total_payable),
        interest_rate=to_money(body.interest_rate),
        collection_frequency=freq,
        duration_count=body.duration_count,
        start_date=body.start_date,
        end_date=end_date,
    )
    db.add(plan)
    db.flush()
    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="chit_plan.created",
        entity_type="chit_plan",
        entity_id=str(plan.id),
        details={"name": plan.name, "chit_value": str(plan.chit_value)},
    )
    db.commit()
    return {
        "plan": {
            "id": str(plan.id),
            "name": plan.name,
            "chit_value": str(plan.chit_value),
            "installment_amount": str(plan.installment_amount),
            "collection_frequency": plan.collection_frequency,
            "duration_count": plan.duration_count,
            "start_date": plan.start_date.isoformat(),
            "end_date": plan.end_date.isoformat(),
            "is_active": plan.is_active,
        }
    }


@router.patch("/plans/{plan_id}")
def update_plan(
    plan_id: uuid.UUID,
    body: UpdatePlanRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    plan = db.scalar(
        select(ChitPlan).where(
            ChitPlan.id == plan_id,
            ChitPlan.organization_id == current_user.organization_id,
        )
    )
    if plan is None:
        raise HTTPException(status_code=404, detail="Chit plan not found.")

    if body.name is not None:
        plan.name = body.name.strip()
    if body.chit_value is not None:
        plan.chit_value = to_money(body.chit_value)
    if body.installment_amount is not None:
        plan.installment_amount = to_money(body.installment_amount)
    if body.non_prized_monthly_due is not None:
        plan.non_prized_monthly_due = to_money(body.non_prized_monthly_due)
    if body.prized_monthly_due is not None:
        plan.prized_monthly_due = to_money(body.prized_monthly_due)
    if body.maturity_payout_amount is not None:
        plan.maturity_payout_amount = to_money(body.maturity_payout_amount)
    if body.early_withdrawal_total_payable is not None:
        plan.early_withdrawal_total_payable = to_money(body.early_withdrawal_total_payable)
    if body.interest_rate is not None:
        plan.interest_rate = to_money(body.interest_rate)
    if body.is_active is not None:
        plan.is_active = body.is_active

    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="chit_plan.updated",
        entity_type="chit_plan",
        entity_id=str(plan.id),
        details={"name": plan.name},
    )
    db.commit()
    return {
        "plan": {
            "id": str(plan.id),
            "name": plan.name,
            "chit_value": str(to_money(plan.chit_value)),
            "installment_amount": str(to_money(plan.installment_amount)),
            "non_prized_monthly_due": str(to_money(plan.non_prized_monthly_due or 0)),
            "prized_monthly_due": str(to_money(plan.prized_monthly_due or 0)),
            "maturity_payout_amount": str(to_money(plan.maturity_payout_amount or 0)),
            "early_withdrawal_total_payable": str(to_money(plan.early_withdrawal_total_payable or 0)),
            "interest_rate": str(to_money(plan.interest_rate or 0)),
            "is_active": plan.is_active,
        }
    }


@router.get("/memberships")
def list_memberships(
    store_id: Optional[uuid.UUID] = None,
    plan_id: Optional[uuid.UUID] = None,
    month: Optional[str] = Query(default=None),  # YYYY-MM
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    month_label, month_start, month_end = _month_bounds(month)
    stmt = select(ChitMembership).where(
        ChitMembership.organization_id == current_user.organization_id
    )
    if store_id:
        stmt = stmt.where(ChitMembership.store_id == store_id)
    if plan_id:
        stmt = stmt.where(ChitMembership.chit_plan_id == plan_id)
    rows = db.scalars(stmt.order_by(ChitMembership.created_at.desc())).all()
    if not rows:
        return {"month": month_label, "memberships": []}

    mem_ids = [m.id for m in rows]
    bal_rows = db.execute(
        select(
            LedgerEntry.membership_id,
            LedgerEntry.entry_type,
            LedgerEntry.direction,
            func.coalesce(func.sum(LedgerEntry.amount), 0),
        )
        .where(
            LedgerEntry.organization_id == current_user.organization_id,
            LedgerEntry.membership_id.in_(mem_ids),
        )
        .group_by(LedgerEntry.membership_id, LedgerEntry.entry_type, LedgerEntry.direction)
    ).all()

    bal_map: dict[uuid.UUID, dict[str, Decimal]] = {
        mid: {"debits": ZERO, "credits": ZERO, "expected": ZERO, "reversals": ZERO}
        for mid in mem_ids
    }
    for mid, entry_type, direction, raw_sum in bal_rows:
        if mid is None:
            continue
        amt = to_money(raw_sum)
        b = bal_map[mid]
        if direction == "debit":
            b["debits"] += amt
            if entry_type == "expected_installment":
                b["expected"] += amt
            elif entry_type == "reversal":
                b["reversals"] += amt
        else:
            b["credits"] += amt

    # Batched monthly confirmed payments per membership (any day of the selected month)
    month_rows = db.execute(
        select(Collection.membership_id, func.coalesce(func.sum(Collection.amount), 0))
        .where(
            Collection.organization_id == current_user.organization_id,
            Collection.membership_id.in_(mem_ids),
            Collection.status == "confirmed",
            Collection.collection_date >= month_start,
            Collection.collection_date <= month_end,
        )
        .group_by(Collection.membership_id)
    ).all()
    month_paid_map = {mid: to_money(amt) for mid, amt in month_rows if mid is not None}

    data = []
    for m in rows:
        b = bal_map[m.id]
        plan_due = (
            to_money(m.chit_plan.prized_monthly_due or 0)
            if m.has_withdrawn
            else to_money(m.chit_plan.non_prized_monthly_due or 0)
        )
        monthly_target = (
            to_money(m.monthly_due_override) if m.monthly_due_override is not None else plan_due
        )
        paid_month = month_paid_map.get(m.id, ZERO)
        remaining_month = max(ZERO, monthly_target - paid_month)
        if monthly_target > ZERO and remaining_month <= ZERO:
            month_status = "fulfilled"
        elif paid_month > ZERO:
            month_status = "partial"
        else:
            month_status = "pending"

        data.append(
            {
                "id": str(m.id),
                "plan_id": str(m.chit_plan_id),
                "plan_name": m.chit_plan.name,
                "store_id": str(m.store_id),
                "store_name": m.store.name,
                "store_section": m.store.section,
                "member_label": m.member_label,
                "status": m.status,
                "has_withdrawn": m.has_withdrawn,
                "withdrawn_date": m.withdrawn_date.isoformat() if m.withdrawn_date else None,
                "withdrawn_amount": str(to_money(m.withdrawn_amount)) if m.withdrawn_amount is not None else None,
                "monthly_due_override": str(to_money(m.monthly_due_override)) if m.monthly_due_override is not None else None,
                "monthly_target": str(monthly_target),
                "paid_this_month": str(paid_month),
                "remaining_this_month": str(remaining_month),
                "month_status": month_status,
                "is_default_for_store": m.is_default_for_store,
                "installment_amount": str(m.chit_plan.installment_amount),
                "expected_amount": str(b["expected"]),
                "collected_amount": str(b["credits"] - b["reversals"]),
                "remaining_amount": str(b["debits"] - b["credits"]),
                "joined_at": m.joined_at.isoformat(),
            }
        )
    return {"month": month_label, "memberships": data}


@router.patch("/memberships/{membership_id}")
def update_membership(
    membership_id: uuid.UUID,
    body: UpdateMembershipRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    """Toggle withdrawn/taken status (switches monthly target e.g. 5000 -> 6000) or update override."""
    membership = db.scalar(
        select(ChitMembership).where(
            ChitMembership.id == membership_id,
            ChitMembership.organization_id == current_user.organization_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Chit membership not found.")

    if body.has_withdrawn is not None:
        membership.has_withdrawn = body.has_withdrawn
        if body.has_withdrawn and membership.withdrawn_date is None and body.withdrawn_date is None:
            membership.withdrawn_date = date.today()
        elif not body.has_withdrawn:
            membership.withdrawn_date = None
            membership.withdrawn_amount = None
    if body.withdrawn_date is not None:
        membership.withdrawn_date = body.withdrawn_date
    if body.withdrawn_amount is not None:
        membership.withdrawn_amount = to_money(body.withdrawn_amount)
    if body.monthly_due_override is not None:
        membership.monthly_due_override = to_money(body.monthly_due_override)
    if body.status is not None:
        membership.status = body.status.strip().lower()
    if body.is_default_for_store is not None:
        if body.is_default_for_store:
            prev_defs = db.scalars(
                select(ChitMembership).where(
                    ChitMembership.organization_id == current_user.organization_id,
                    ChitMembership.store_id == membership.store_id,
                    ChitMembership.id != membership.id,
                    ChitMembership.is_default_for_store.is_(True),
                )
            ).all()
            for p in prev_defs:
                p.is_default_for_store = False
        membership.is_default_for_store = body.is_default_for_store

    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="chit_membership.updated",
        entity_type="chit_membership",
        entity_id=str(membership.id),
        details={
            "has_withdrawn": membership.has_withdrawn,
            "withdrawn_date": membership.withdrawn_date.isoformat() if membership.withdrawn_date else None,
        },
    )
    db.commit()
    db.refresh(membership)
    plan_due = (
        to_money(membership.chit_plan.prized_monthly_due or 0)
        if membership.has_withdrawn
        else to_money(membership.chit_plan.non_prized_monthly_due or 0)
    )
    effective_target = (
        to_money(membership.monthly_due_override)
        if membership.monthly_due_override is not None
        else plan_due
    )
    return {
        "membership": {
            "id": str(membership.id),
            "has_withdrawn": membership.has_withdrawn,
            "withdrawn_date": membership.withdrawn_date.isoformat() if membership.withdrawn_date else None,
            "monthly_target": str(effective_target),
        }
    }


@router.post("/plans/{plan_id}/memberships", status_code=status.HTTP_201_CREATED)
def enroll_member(
    plan_id: uuid.UUID,
    body: EnrollMemberRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    plan = db.scalar(
        select(ChitPlan).where(
            ChitPlan.id == plan_id,
            ChitPlan.organization_id == current_user.organization_id,
        )
    )
    if plan is None:
        raise HTTPException(status_code=404, detail="Chit plan not found.")

    store = db.scalar(
        select(Store).where(
            Store.id == body.store_id,
            Store.organization_id == current_user.organization_id,
        )
    )
    if store is None:
        raise HTTPException(status_code=404, detail="Store not found.")

    if body.is_default_for_store:
        existing_defaults = db.scalars(
            select(ChitMembership).where(
                ChitMembership.organization_id == current_user.organization_id,
                ChitMembership.store_id == store.id,
                ChitMembership.is_default_for_store.is_(True),
            )
        ).all()
        for prev in existing_defaults:
            prev.is_default_for_store = False

    joined = body.joined_at or date.today()
    membership = ChitMembership(
        organization_id=current_user.organization_id,
        chit_plan_id=plan.id,
        store_id=store.id,
        member_label=body.member_label.strip() or "Primary",
        is_default_for_store=body.is_default_for_store,
        joined_at=joined,
    )
    db.add(membership)
    db.flush()

    created_schedules = 0
    if body.generate_installments:
        count = min(body.schedule_count or plan.duration_count, plan.duration_count)
        new_schedules: list[InstallmentSchedule] = []
        new_ledger: list[LedgerEntry] = []
        for i in range(count):
            due = _advance_date(joined, plan.collection_frequency, i)
            sched_id = uuid.uuid4()
            new_schedules.append(
                InstallmentSchedule(
                    id=sched_id,
                    organization_id=current_user.organization_id,
                    membership_id=membership.id,
                    store_id=store.id,
                    installment_no=i + 1,
                    due_date=due,
                    expected_amount=plan.installment_amount,
                )
            )
            new_ledger.append(
                LedgerEntry(
                    organization_id=current_user.organization_id,
                    store_id=store.id,
                    membership_id=membership.id,
                    schedule_id=sched_id,
                    entry_type="expected_installment",
                    direction="debit",
                    amount=plan.installment_amount,
                    entry_date=due,
                    description=f"{plan.name} — Installment #{i + 1}",
                    created_by=current_user.id,
                )
            )
        # Bulk insert all schedules & ledger debits in just 2 round-trips
        db.add_all(new_schedules)
        db.flush()
        db.add_all(new_ledger)
        created_schedules = len(new_schedules)

    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="chit_membership.created",
        entity_type="chit_membership",
        entity_id=str(membership.id),
        details={
            "plan_name": plan.name,
            "store_name": store.name,
            "is_default_for_store": membership.is_default_for_store,
            "schedules_created": created_schedules,
        },
    )
    db.commit()
    return {
        "membership": {
            "id": str(membership.id),
            "plan_id": str(plan.id),
            "store_id": str(store.id),
            "member_label": membership.member_label,
            "is_default_for_store": membership.is_default_for_store,
            "schedules_created": created_schedules,
        }
    }
