"""Chit plan management, membership enrollment, and installment schedule endpoints."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.database import get_db
from app.db_models import (
    ChitMembership,
    ChitPlan,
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
    collection_frequency: str = "daily"  # daily | weekly | monthly
    duration_count: int = Field(gt=0, le=1000)
    start_date: date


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


@router.get("/memberships")
def list_memberships(
    store_id: Optional[uuid.UUID] = None,
    plan_id: Optional[uuid.UUID] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(ChitMembership).where(
        ChitMembership.organization_id == current_user.organization_id
    )
    if store_id:
        stmt = stmt.where(ChitMembership.store_id == store_id)
    if plan_id:
        stmt = stmt.where(ChitMembership.chit_plan_id == plan_id)
    rows = db.scalars(stmt.order_by(ChitMembership.created_at.desc())).all()
    if not rows:
        return {"memberships": []}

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

    data = []
    for m in rows:
        b = bal_map[m.id]
        data.append(
            {
                "id": str(m.id),
                "plan_id": str(m.chit_plan_id),
                "plan_name": m.chit_plan.name,
                "store_id": str(m.store_id),
                "store_name": m.store.name,
                "member_label": m.member_label,
                "status": m.status,
                "is_default_for_store": m.is_default_for_store,
                "installment_amount": str(m.chit_plan.installment_amount),
                "expected_amount": str(b["expected"]),
                "collected_amount": str(b["credits"] - b["reversals"]),
                "remaining_amount": str(b["debits"] - b["credits"]),
                "joined_at": m.joined_at.isoformat(),
            }
        )
    return {"memberships": data}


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
