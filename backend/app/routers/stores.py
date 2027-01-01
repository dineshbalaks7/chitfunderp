"""Store management endpoints with alias uniqueness, agent assignments, and balances."""

from __future__ import annotations

import calendar
from datetime import date
import uuid
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.audit import record_audit
from app.database import get_db
from app.db_models import (
    ChitMembership,
    Collection,
    LedgerEntry,
    Store,
    StoreAlias,
    StoreAssignment,
    User,
)
from app.ledger import ZERO, compute_store_balance, to_money
from app.security import get_current_user, require_roles
from app.store_registry import normalize_text

router = APIRouter(prefix="/api/stores", tags=["stores"])


class CreateStoreRequest(BaseModel):
    store_code: Optional[str] = Field(default=None, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    section: Optional[str] = Field(default=None, max_length=40)
    owner_name: Optional[str] = None
    mobile_number: Optional[str] = None
    address: Optional[str] = None
    collection_frequency: str = "daily"
    aliases: list[str] = Field(default_factory=list)
    assigned_agent_id: Optional[uuid.UUID] = None


def _generate_store_code(db: Session, org_id: uuid.UUID, section: Optional[str]) -> str:
    """Auto-generate the next sequential customer code from the section (e.g. 'A-001', 'அ-001')."""
    prefix = section.strip() if section and section.strip() else "CUST"
    if prefix.isascii():
        prefix = prefix.upper()
    existing_codes = db.scalars(
        select(Store.store_code).where(
            Store.organization_id == org_id,
            Store.store_code.like(f"{prefix}-%"),
        )
    ).all()

    max_num = 0
    for code in existing_codes:
        suffix = code[len(prefix) + 1 :]
        if suffix.isdigit():
            max_num = max(max_num, int(suffix))
    return f"{prefix}-{max_num + 1:03d}"


class UpdateStoreRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    section: Optional[str] = Field(default=None, max_length=40)
    owner_name: Optional[str] = None
    mobile_number: Optional[str] = None
    address: Optional[str] = None
    collection_frequency: Optional[str] = None
    is_active: Optional[bool] = None
    aliases: Optional[list[str]] = None
    assigned_agent_id: Optional[uuid.UUID] = None


class LearnAliasRequest(BaseModel):
    alias: str = Field(min_length=1, max_length=120)


_GENERIC_STORE_SUFFIXES = frozenset(
    {
        "store",
        "stores",
        "trader",
        "traders",
        "enterprise",
        "enterprises",
        "commission",
        "agency",
        "agencies",
        "mart",
        "shop",
        "shops",
        "company",
        "co",
        "ltd",
        "pvt",
        "and",
        "the",
        "ஸ்டோர்",
        "ஸ்டோர்ஸ்",
        "டிரேடர்ஸ்",
        "ஏஜென்சி",
        "கடை",
    }
)


def _auto_generate_aliases(name: str) -> list[str]:
    """Deterministically generate clean spoken aliases from the customer name only."""
    candidates: list[str] = []
    cleaned_name = " ".join(name.replace(".", " ").split()).strip()
    if not cleaned_name:
        return candidates

    raw_words = [w for w in cleaned_name.split(" ") if w]
    core_words = [w for w in raw_words if w.casefold() not in _GENERIC_STORE_SUFFIXES]
    if not core_words:
        core_words = raw_words[:1]

    # 1. Core name without generic business suffixes (e.g. "AK Commission" -> "AK", "Muthu Stores" -> "Muthu")
    core_phrase = " ".join(core_words)
    if core_phrase and core_phrase.casefold() != cleaned_name.casefold():
        candidates.append(core_phrase)

    # 2. First distinctive word (e.g. "Raja General Mart" -> "Raja")
    first = core_words[0]
    if len(first) >= 2:
        candidates.append(first)

    # 3. Initialism expansions (e.g. "AK" -> "A K", "S K" -> "SK")
    if len(core_words) == 1 and first.isascii() and first.isalpha() and 2 <= len(first) <= 3:
        compact = first.upper()
        spaced = " ".join(compact)
        candidates.append(compact)
        candidates.append(spaced)
    elif (
        2 <= len(core_words) <= 3
        and all(len(w) == 1 and w.isascii() and w.isalpha() for w in core_words)
    ):
        spaced = " ".join(w.upper() for w in core_words)
        compact = "".join(w.upper() for w in core_words)
        candidates.append(compact)
        candidates.append(spaced)

    # Dedupe preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for c in candidates:
        norm = normalize_text(c)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        unique.append(c)
    return unique


def _validate_and_dedupe_aliases(aliases: list[str]) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw in aliases:
        clean = raw.strip()
        if not clean:
            continue
        norm = normalize_text(clean)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        result.append((clean, norm))
    return result


def _serialize_store(db: Session, store: Store, user: User) -> dict:
    bal = compute_store_balance(db, user.organization_id, store.id)
    active_assignments = [
        {"agent_id": str(a.agent_id), "agent_name": a.agent.full_name}
        for a in store.assignments
        if a.is_active
    ]
    memberships = db.scalars(
        select(ChitMembership).where(
            ChitMembership.organization_id == user.organization_id,
            ChitMembership.store_id == store.id,
        )
    ).all()
    return {
        "id": str(store.id),
        "store_code": store.store_code,
        "name": store.name,
        "section": store.section,
        "owner_name": store.owner_name,
        "mobile_number": store.mobile_number,
        "address": store.address,
        "collection_frequency": store.collection_frequency,
        "is_active": store.is_active,
        "aliases": [a.alias for a in store.aliases],
        "assigned_agents": active_assignments,
        "membership_count": len(memberships),
        "expected_amount": str(bal["expected"]),
        "collected_amount": str(bal["collected"]),
        "outstanding_balance": str(bal["outstanding"]),
    }


def _serialize_stores_bulk(db: Session, stores: list[Store], user: User) -> list[dict]:
    """Serialize a list of stores using batched GROUP BY queries (avoids N+1 round-trips)."""
    if not stores:
        return []

    store_ids = [s.id for s in stores]

    # Batch 1: Ledger totals grouped by (store_id, entry_type, direction)
    ledger_rows = db.execute(
        select(
            LedgerEntry.store_id,
            LedgerEntry.entry_type,
            LedgerEntry.direction,
            func.coalesce(func.sum(LedgerEntry.amount), 0),
        )
        .where(
            LedgerEntry.organization_id == user.organization_id,
            LedgerEntry.store_id.in_(store_ids),
        )
        .group_by(LedgerEntry.store_id, LedgerEntry.entry_type, LedgerEntry.direction)
    ).all()

    bal_map: dict[uuid.UUID, dict[str, object]] = {
        sid: {"debits": ZERO, "credits": ZERO, "expected": ZERO, "reversals": ZERO}
        for sid in store_ids
    }
    for sid, entry_type, direction, raw_sum in ledger_rows:
        amt = to_money(raw_sum)
        b = bal_map[sid]
        if direction == "debit":
            b["debits"] = b["debits"] + amt  # type: ignore[operator]
            if entry_type == "expected_installment":
                b["expected"] = b["expected"] + amt  # type: ignore[operator]
            elif entry_type == "reversal":
                b["reversals"] = b["reversals"] + amt  # type: ignore[operator]
        elif direction == "credit":
            b["credits"] = b["credits"] + amt  # type: ignore[operator]

    # Batch 2: Active memberships (joined with ChitPlan) for count, daily amount & withdrawn status
    mem_rows = db.scalars(
        select(ChitMembership)
        .where(
            ChitMembership.organization_id == user.organization_id,
            ChitMembership.store_id.in_(store_ids),
            ChitMembership.status == "active",
        )
        .order_by(ChitMembership.is_default_for_store.desc(), ChitMembership.created_at.asc())
    ).all()
    mem_by_store: dict[uuid.UUID, list[ChitMembership]] = {}
    for m in mem_rows:
        mem_by_store.setdefault(m.store_id, []).append(m)

    result: list[dict] = []
    for store in stores:
        b = bal_map[store.id]
        expected = b["expected"]  # type: ignore[assignment]
        collected = b["credits"] - b["reversals"]  # type: ignore[operator]
        outstanding = b["debits"] - b["credits"]  # type: ignore[operator]
        active_assignments = [
            {"agent_id": str(a.agent_id), "agent_name": a.agent.full_name}
            for a in store.assignments
            if a.is_active
        ]
        m_list = mem_by_store.get(store.id, [])
        total_daily = sum((to_money(m.chit_plan.installment_amount) for m in m_list), ZERO)
        total_chit_val = sum((to_money(m.chit_plan.chit_value) for m in m_list), ZERO)
        any_withdrawn = any(m.has_withdrawn for m in m_list) if m_list else None
        ongoing_inst = None
        total_inst = None
        if m_list:
            primary = m_list[0]
            today = date.today()
            months_elapsed = (today.year - primary.joined_at.year) * 12 + (today.month - primary.joined_at.month) + 1
            total_inst = primary.chit_plan.duration_count
            ongoing_inst = max(1, min(months_elapsed, total_inst))
        result.append(
            {
                "id": str(store.id),
                "store_code": store.store_code,
                "name": store.name,
                "section": store.section,
                "owner_name": store.owner_name,
                "mobile_number": store.mobile_number,
                "address": store.address,
                "collection_frequency": store.collection_frequency,
                "is_active": store.is_active,
                "aliases": [a.alias for a in store.aliases],
                "assigned_agents": active_assignments,
                "membership_count": len(m_list),
                "daily_amount": str(total_daily) if m_list else None,
                "chit_value": str(total_chit_val) if m_list else None,
                "has_withdrawn": any_withdrawn,
                "ongoing_installment": ongoing_inst,
                "total_installments": total_inst,
                "active_plan_names": [m.chit_plan.name for m in m_list],
                "expected_amount": str(expected),
                "collected_amount": str(collected),
                "outstanding_balance": str(outstanding),
            }
        )
    return result


@router.get("")
def list_stores(
    search: Optional[str] = Query(default=None),
    section: Optional[str] = Query(default=None),
    include_inactive: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    stmt = (
        select(Store)
        .options(selectinload(Store.aliases), selectinload(Store.assignments))
        .where(Store.organization_id == current_user.organization_id)
        .order_by(Store.section.asc(), Store.name.asc())
    )
    if section and section.strip():
        stmt = stmt.where(Store.section == section.strip())
    if not include_inactive:
        stmt = stmt.where(Store.is_active.is_(True))
    if current_user.role.name != "admin":
        assigned_subq = select(StoreAssignment.store_id).where(
            StoreAssignment.organization_id == current_user.organization_id,
            StoreAssignment.agent_id == current_user.id,
            StoreAssignment.is_active.is_(True),
        )
        stmt = stmt.where(Store.id.in_(assigned_subq))

    stores = db.scalars(stmt).all()
    if search:
        q = search.strip().casefold()
        stores = [
            s
            for s in stores
            if q in s.name.casefold()
            or q in s.store_code.casefold()
            or (s.section and q in s.section.casefold())
            or any(q in a.alias.casefold() for a in s.aliases)
        ]

    # Distinct sections in org for filter chips (supports A, B, C, Tamil letters)
    all_sections = sorted(
        {
            sec
            for sec in db.scalars(
                select(Store.section).where(
                    Store.organization_id == current_user.organization_id,
                    Store.section.is_not(None),
                    Store.section != "",
                )
            ).all()
            if sec
        }
    )

    return {
        "stores": _serialize_stores_bulk(db, stores, current_user),
        "sections": all_sections,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_store(
    body: CreateStoreRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    raw_section = body.section.strip() if body.section and body.section.strip() else None
    if body.store_code and body.store_code.strip():
        code = body.store_code.strip().upper()
    else:
        code = _generate_store_code(db, current_user.organization_id, raw_section)

    if db.scalar(
        select(Store).where(
            Store.organization_id == current_user.organization_id,
            Store.store_code == code,
        )
    ):
        raise HTTPException(status_code=409, detail=f"Customer code '{code}' already exists.")

    if body.aliases:
        clean_aliases = _validate_and_dedupe_aliases(body.aliases)
        for raw_alias, norm in clean_aliases:
            conflict = db.scalar(
                select(StoreAlias).where(
                    StoreAlias.organization_id == current_user.organization_id,
                    StoreAlias.normalized_alias == norm,
                )
            )
            if conflict is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"Alias '{raw_alias}' is already assigned to another store in this organization.",
                )
    else:
        # Auto-generate spoken aliases and silently skip any already owned by another customer
        generated = _validate_and_dedupe_aliases(_auto_generate_aliases(body.name))
        existing_norms = set(
            db.scalars(
                select(StoreAlias.normalized_alias).where(
                    StoreAlias.organization_id == current_user.organization_id
                )
            ).all()
        )
        clean_aliases = [(raw, norm) for raw, norm in generated if norm not in existing_norms]

    store = Store(
        organization_id=current_user.organization_id,
        store_code=code,
        name=body.name.strip(),
        section=body.section.strip() if body.section and body.section.strip() else None,
        owner_name=body.owner_name.strip() if body.owner_name else None,
        mobile_number=body.mobile_number.strip() if body.mobile_number else None,
        address=body.address.strip() if body.address else None,
        collection_frequency=body.collection_frequency.strip().lower(),
    )
    db.add(store)
    db.flush()

    for raw_alias, norm in clean_aliases:
        db.add(
            StoreAlias(
                organization_id=current_user.organization_id,
                store_id=store.id,
                alias=raw_alias,
                normalized_alias=norm,
            )
        )

    if body.assigned_agent_id is not None:
        agent = db.scalar(
            select(User).where(
                User.id == body.assigned_agent_id,
                User.organization_id == current_user.organization_id,
                User.is_active.is_(True),
            )
        )
        if agent is None:
            raise HTTPException(status_code=404, detail="Assigned agent not found.")
        db.add(
            StoreAssignment(
                organization_id=current_user.organization_id,
                store_id=store.id,
                agent_id=agent.id,
            )
        )

    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="store.created",
        entity_type="store",
        entity_id=str(store.id),
        details={"store_code": code, "name": store.name, "aliases": [a for a, _ in clean_aliases]},
    )
    db.commit()
    db.refresh(store)
    return {"store": _serialize_store(db, store, current_user)}


@router.get("/{store_id}")
def get_store_detail(
    store_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    store = db.scalar(
        select(Store)
        .options(selectinload(Store.aliases), selectinload(Store.assignments))
        .where(
            Store.id == store_id,
            Store.organization_id == current_user.organization_id,
        )
    )
    if store is None:
        raise HTTPException(status_code=404, detail="Store not found.")

    if current_user.role.name != "admin":
        assigned = db.scalar(
            select(StoreAssignment).where(
                StoreAssignment.organization_id == current_user.organization_id,
                StoreAssignment.store_id == store.id,
                StoreAssignment.agent_id == current_user.id,
                StoreAssignment.is_active.is_(True),
            )
        )
        if assigned is None:
            raise HTTPException(status_code=403, detail="Store is not assigned to you.")

    history = db.scalars(
        select(Collection)
        .where(
            Collection.organization_id == current_user.organization_id,
            Collection.store_id == store.id,
        )
        .order_by(Collection.collection_date.desc(), Collection.created_at.desc())
        .limit(50)
    ).all()

    # Calculate actual average daily payment from confirmed collections
    confirmed_hist = [c for c in history if c.status == "confirmed"]
    by_day: dict[date, Decimal] = {}
    for c in confirmed_hist:
        by_day[c.collection_date] = by_day.get(c.collection_date, ZERO) + to_money(c.amount)
    avg_daily = (
        to_money(sum(by_day.values(), ZERO) / Decimal(len(by_day)))
        if by_day
        else ZERO
    )

    # Current month bounds for monthly target progress
    today = date.today()
    month_start = date(today.year, today.month, 1)
    month_end = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])

    memberships = db.scalars(
        select(ChitMembership)
        .where(
            ChitMembership.organization_id == current_user.organization_id,
            ChitMembership.store_id == store.id,
        )
        .order_by(ChitMembership.is_default_for_store.desc(), ChitMembership.created_at.asc())
    ).all()

    mem_ids = [m.id for m in memberships]
    month_paid_map: dict[uuid.UUID, Decimal] = {}
    if mem_ids:
        m_rows = db.execute(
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
        month_paid_map = {mid: to_money(amt) for mid, amt in m_rows if mid is not None}

    memberships_payload = []
    for m in memberships:
        plan = m.chit_plan
        plan_due = (
            to_money(plan.prized_monthly_due or 0)
            if m.has_withdrawn
            else to_money(plan.non_prized_monthly_due or 0)
        )
        target = to_money(m.monthly_due_override) if m.monthly_due_override is not None else plan_due
        paid_month = month_paid_map.get(m.id, ZERO)
        rem_month = max(ZERO, target - paid_month)
        month_status = (
            "fulfilled" if (target > ZERO and rem_month <= ZERO) else ("partial" if paid_month > ZERO else "pending")
        )
        memberships_payload.append(
            {
                "id": str(m.id),
                "plan_name": plan.name,
                "chit_value": str(to_money(plan.chit_value)),
                "daily_amount": str(to_money(plan.installment_amount)),
                "interest_rate": str(to_money(plan.interest_rate or 0)),
                "maturity_payout_amount": str(to_money(plan.maturity_payout_amount or 0)),
                "early_withdrawal_total_payable": str(to_money(plan.early_withdrawal_total_payable or 0)),
                "member_label": m.member_label,
                "status": m.status,
                "has_withdrawn": m.has_withdrawn,
                "withdrawn_date": m.withdrawn_date.isoformat() if m.withdrawn_date else None,
                "monthly_target": str(target),
                "paid_this_month": str(paid_month),
                "remaining_this_month": str(rem_month),
                "month_status": month_status,
            }
        )

    return {
        "store": _serialize_store(db, store, current_user),
        "month": f"{today.year:04d}-{today.month:02d}",
        "avg_daily_payment": str(avg_daily),
        "payment_days_count": len(by_day),
        "memberships": memberships_payload,
        "collections": [
            {
                "id": str(c.id),
                "amount": str(c.amount),
                "payment_method": c.payment_method,
                "source": c.source,
                "collection_date": c.collection_date.isoformat(),
                "status": c.status,
                "agent_name": c.agent.full_name,
                "remarks": c.remarks,
            }
            for c in history
        ],
    }


@router.patch("/{store_id}")
def update_store(
    store_id: uuid.UUID,
    body: UpdateStoreRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    store = db.scalar(
        select(Store)
        .options(selectinload(Store.aliases), selectinload(Store.assignments))
        .where(
            Store.id == store_id,
            Store.organization_id == current_user.organization_id,
        )
    )
    if store is None:
        raise HTTPException(status_code=404, detail="Store not found.")

    if body.name is not None:
        store.name = body.name.strip()
    if body.section is not None:
        store.section = body.section.strip() or None
    if body.owner_name is not None:
        store.owner_name = body.owner_name.strip() or None
    if body.mobile_number is not None:
        store.mobile_number = body.mobile_number.strip() or None
    if body.address is not None:
        store.address = body.address.strip() or None
    if body.collection_frequency is not None:
        store.collection_frequency = body.collection_frequency.strip().lower()
    if body.is_active is not None:
        store.is_active = body.is_active

    if body.aliases is not None:
        clean_aliases = _validate_and_dedupe_aliases(body.aliases)
        for raw_alias, norm in clean_aliases:
            conflict = db.scalar(
                select(StoreAlias).where(
                    StoreAlias.organization_id == current_user.organization_id,
                    StoreAlias.normalized_alias == norm,
                    StoreAlias.store_id != store.id,
                )
            )
            if conflict is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"Alias '{raw_alias}' is already assigned to another store.",
                )
        for existing in list(store.aliases):
            db.delete(existing)
        db.flush()
        for raw_alias, norm in clean_aliases:
            db.add(
                StoreAlias(
                    organization_id=current_user.organization_id,
                    store_id=store.id,
                    alias=raw_alias,
                    normalized_alias=norm,
                )
            )

    if body.assigned_agent_id is not None:
        agent = db.scalar(
            select(User).where(
                User.id == body.assigned_agent_id,
                User.organization_id == current_user.organization_id,
                User.is_active.is_(True),
            )
        )
        if agent is None:
            raise HTTPException(status_code=404, detail="Assigned agent not found.")
        exists = db.scalar(
            select(StoreAssignment).where(
                StoreAssignment.organization_id == current_user.organization_id,
                StoreAssignment.store_id == store.id,
                StoreAssignment.agent_id == agent.id,
            )
        )
        if exists is None:
            db.add(
                StoreAssignment(
                    organization_id=current_user.organization_id,
                    store_id=store.id,
                    agent_id=agent.id,
                    is_active=True,
                )
            )
        else:
            exists.is_active = True

    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="store.updated",
        entity_type="store",
        entity_id=str(store.id),
        details={"name": store.name, "is_active": store.is_active},
    )
    db.commit()
    db.refresh(store)
    return {"store": _serialize_store(db, store, current_user)}


@router.post("/{store_id}/learn-alias")
def learn_store_alias(
    store_id: uuid.UUID,
    body: LearnAliasRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Persist a user-reviewed spoken phrase as a permanent alias for future voice sessions."""
    store = db.scalar(
        select(Store)
        .options(selectinload(Store.aliases))
        .where(
            Store.id == store_id,
            Store.organization_id == current_user.organization_id,
            Store.is_active.is_(True),
        )
    )
    if store is None:
        raise HTTPException(status_code=404, detail="Customer not found.")

    if current_user.role.name != "admin":
        assigned = db.scalar(
            select(StoreAssignment).where(
                StoreAssignment.organization_id == current_user.organization_id,
                StoreAssignment.store_id == store.id,
                StoreAssignment.agent_id == current_user.id,
                StoreAssignment.is_active.is_(True),
            )
        )
        if assigned is None:
            raise HTTPException(status_code=403, detail="You are not assigned to this customer.")

    clean = body.alias.strip()
    norm = normalize_text(clean)
    if not norm or norm.replace(" ", "").isdigit() or norm == "unassigned":
        raise HTTPException(status_code=400, detail="Spoken phrase cannot be learned as an alias.")

    existing = db.scalar(
        select(StoreAlias).where(
            StoreAlias.organization_id == current_user.organization_id,
            StoreAlias.normalized_alias == norm,
        )
    )
    if existing is not None:
        if existing.store_id == store.id:
            return {
                "learned": False,
                "alias": clean,
                "store_name": store.name,
                "message": f'"{clean}" is already linked to {store.name}.',
            }
        raise HTTPException(
            status_code=409,
            detail=f'Alias "{clean}" is already assigned to another customer.',
        )

    db.add(
        StoreAlias(
            organization_id=current_user.organization_id,
            store_id=store.id,
            alias=clean,
            normalized_alias=norm,
        )
    )
    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="store_alias.learned",
        entity_type="store",
        entity_id=str(store.id),
        details={"alias": clean, "store_name": store.name},
    )
    db.commit()
    return {
        "learned": True,
        "alias": clean,
        "store_name": store.name,
        "message": f'Learned "{clean}" → {store.name} for future recordings.',
    }
