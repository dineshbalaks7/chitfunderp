"""Manual collections, atomic voice batch confirmation, ledger statements, and reversals."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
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
    Collection,
    CollectionSession,
    CorrectionRequest,
    LedgerEntry,
    OrganizationSettings,
    Store,
    StoreAssignment,
    TransactionReversal,
    User,
    VoiceTranscript,
)
from app.ledger import (
    compute_store_balance,
    post_collection_ledger_entry,
    reverse_collection_atomic,
    to_money,
)
from app.security import get_current_user, require_roles

router = APIRouter(prefix="/api", tags=["collections"])


class ManualCollectionRequest(BaseModel):
    store_id: uuid.UUID
    membership_id: Optional[uuid.UUID] = None
    amount: Decimal = Field(gt=0)
    payment_method: str = "cash"  # cash | upi | bank
    collection_date: Optional[date] = None
    remarks: Optional[str] = None
    client_transaction_id: str = Field(min_length=4, max_length=120)


class VoiceBatchEntry(BaseModel):
    store_id: uuid.UUID
    membership_id: Optional[uuid.UUID] = None
    amount: Decimal = Field(gt=0)
    payment_method: str = "cash"
    remarks: Optional[str] = None
    client_transaction_id: str = Field(min_length=4, max_length=120)


class VoiceBatchConfirmRequest(BaseModel):
    idempotency_key: str = Field(min_length=4, max_length=120)
    collection_date: Optional[date] = None
    transcript_text: Optional[str] = None
    source: str = "sarvam"
    entries: list[VoiceBatchEntry] = Field(min_length=1)


class CreateCorrectionRequest(BaseModel):
    collection_id: uuid.UUID
    request_type: str = "correct"  # correct | reverse
    proposed_amount: Optional[Decimal] = Field(default=None, gt=0)
    proposed_store_id: Optional[uuid.UUID] = None
    reason: str = Field(min_length=3, max_length=500)


class ReviewCorrectionRequest(BaseModel):
    decision: str  # approve | reject
    review_notes: Optional[str] = None


def _get_org_settings(db: Session, org_id: uuid.UUID) -> OrganizationSettings:
    cfg = db.scalar(
        select(OrganizationSettings).where(OrganizationSettings.organization_id == org_id)
    )
    if cfg is not None:
        return cfg
    cfg = OrganizationSettings(organization_id=org_id, brand_display_name="Sivalingam Chit Funds")
    db.add(cfg)
    db.flush()
    return cfg


def _assert_backdate_allowed(user: User, coll_date: date, cfg: OrganizationSettings) -> None:
    today = date.today()
    if coll_date > today:
        raise HTTPException(status_code=400, detail="Future-dated collections are not permitted.")
    if user.role.name != "admin":
        max_days = cfg.allow_agent_backdated_days
        if (today - coll_date).days > max_days:
            raise HTTPException(
                status_code=403,
                detail=f"Backdated entries older than {max_days} day(s) require Administrator approval.",
            )


def _assert_store_authorized(db: Session, user: User, store_id: uuid.UUID) -> Store:
    store = db.scalar(
        select(Store).where(
            Store.id == store_id,
            Store.organization_id == user.organization_id,
            Store.is_active.is_(True),
        )
    )
    if store is None:
        raise HTTPException(status_code=404, detail=f"Active store {store_id} not found.")
    if user.role.name != "admin":
        assigned = db.scalar(
            select(StoreAssignment).where(
                StoreAssignment.organization_id == user.organization_id,
                StoreAssignment.store_id == store.id,
                StoreAssignment.agent_id == user.id,
                StoreAssignment.is_active.is_(True),
            )
        )
        if assigned is None:
            raise HTTPException(
                status_code=403, detail=f"You are not assigned to store '{store.name}'."
            )
    return store


def _resolve_membership(
    db: Session,
    user: User,
    store: Store,
    requested_membership_id: Optional[uuid.UUID],
    require_allocation: bool,
) -> Optional[uuid.UUID]:
    if requested_membership_id is not None:
        mem = db.scalar(
            select(ChitMembership).where(
                ChitMembership.id == requested_membership_id,
                ChitMembership.organization_id == user.organization_id,
                ChitMembership.store_id == store.id,
                ChitMembership.status == "active",
            )
        )
        if mem is None:
            raise HTTPException(
                status_code=400,
                detail=f"Selected chit membership does not belong to active store '{store.name}'.",
            )
        return mem.id

    active_mems = db.scalars(
        select(ChitMembership).where(
            ChitMembership.organization_id == user.organization_id,
            ChitMembership.store_id == store.id,
            ChitMembership.status == "active",
        )
    ).all()

    if len(active_mems) == 0:
        return None
    if len(active_mems) == 1:
        return active_mems[0].id

    defaults = [m for m in active_mems if m.is_default_for_store]
    if len(defaults) == 1:
        return defaults[0].id

    if require_allocation:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Store '{store.name}' has {len(active_mems)} active chit memberships and no default. "
                "Please select a membership allocation before confirming."
            ),
        )
    return None


@router.post("/collections/manual", status_code=status.HTTP_201_CREATED)
def create_manual_collection(
    body: ManualCollectionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    # Idempotency check
    existing = db.scalar(
        select(Collection).where(
            Collection.organization_id == current_user.organization_id,
            Collection.client_transaction_id == body.client_transaction_id,
        )
    )
    if existing is not None:
        return {
            "duplicate": True,
            "collection": _serialize_collection(existing),
        }

    cfg = _get_org_settings(db, current_user.organization_id)
    coll_date = body.collection_date or date.today()
    _assert_backdate_allowed(current_user, coll_date, cfg)
    store = _assert_store_authorized(db, current_user, body.store_id)
    membership_id = _resolve_membership(
        db, current_user, store, body.membership_id, cfg.require_membership_allocation
    )

    pay_method = body.payment_method.strip().lower()
    if pay_method not in {"cash", "upi", "bank"}:
        raise HTTPException(status_code=400, detail="Payment method must be cash, upi, or bank.")

    amount = to_money(body.amount)
    if amount <= Decimal("0.00"):
        raise HTTPException(status_code=400, detail="Amount must be greater than zero.")

    coll = Collection(
        organization_id=current_user.organization_id,
        store_id=store.id,
        membership_id=membership_id,
        agent_id=current_user.id,
        client_transaction_id=body.client_transaction_id,
        amount=amount,
        payment_method=pay_method,
        source="manual",
        collection_date=coll_date,
        remarks=body.remarks.strip() if body.remarks else None,
        status="confirmed",
    )
    db.add(coll)
    db.flush()

    post_collection_ledger_entry(db, collection=coll, actor_user_id=current_user.id)
    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="collection.manual_created",
        entity_type="collection",
        entity_id=str(coll.id),
        details={"store": store.name, "amount": str(amount), "payment_method": pay_method},
    )
    db.commit()
    db.refresh(coll)
    return {"duplicate": False, "collection": _serialize_collection(coll)}


@router.post("/collections/voice/confirm", status_code=status.HTTP_201_CREATED)
def confirm_voice_batch(
    body: VoiceBatchConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    # Session-level idempotency check
    existing_session = db.scalar(
        select(CollectionSession).where(
            CollectionSession.organization_id == current_user.organization_id,
            CollectionSession.idempotency_key == body.idempotency_key,
        )
    )
    if existing_session is not None:
        return {
            "duplicate": True,
            "session_id": str(existing_session.id),
            "total_amount": str(existing_session.total_amount),
            "entry_count": existing_session.entry_count,
        }

    cfg = _get_org_settings(db, current_user.organization_id)
    coll_date = body.collection_date or date.today()
    _assert_backdate_allowed(current_user, coll_date, cfg)

    # Validate EVERY entry BEFORE mutating anything (atomic rollback guarantee)
    seen_tx_ids: set[str] = set()
    validated: list[tuple[Store, Optional[uuid.UUID], Decimal, str, Optional[str], str]] = []
    errors: list[str] = []

    for idx, item in enumerate(body.entries, start=1):
        if item.client_transaction_id in seen_tx_ids:
            errors.append(f"Row {idx}: duplicate client_transaction_id '{item.client_transaction_id}'.")
            continue
        seen_tx_ids.add(item.client_transaction_id)

        dup_db = db.scalar(
            select(Collection.id).where(
                Collection.organization_id == current_user.organization_id,
                Collection.client_transaction_id == item.client_transaction_id,
            )
        )
        if dup_db is not None:
            errors.append(f"Row {idx}: transaction '{item.client_transaction_id}' was already saved.")
            continue

        try:
            store = _assert_store_authorized(db, current_user, item.store_id)
            membership_id = _resolve_membership(
                db, current_user, store, item.membership_id, cfg.require_membership_allocation
            )
        except HTTPException as exc:
            errors.append(f"Row {idx}: {exc.detail}")
            continue

        amt = to_money(item.amount)
        if amt <= Decimal("0.00"):
            errors.append(f"Row {idx}: amount must be greater than zero.")
            continue

        pay_method = item.payment_method.strip().lower()
        if pay_method not in {"cash", "upi", "bank"}:
            errors.append(f"Row {idx}: invalid payment method '{item.payment_method}'.")
            continue

        validated.append((store, membership_id, amt, pay_method, item.remarks, item.client_transaction_id))

    if errors:
        raise HTTPException(
            status_code=400,
            detail={"message": "Voice batch validation failed. Nothing was saved.", "errors": errors},
        )

    total_amount = sum((v[2] for v in validated), Decimal("0.00"))
    session = CollectionSession(
        organization_id=current_user.organization_id,
        agent_id=current_user.id,
        source="voice",
        idempotency_key=body.idempotency_key,
        collection_date=coll_date,
        status="confirmed",
        total_amount=total_amount,
        entry_count=len(validated),
        confirmed_at=datetime.now(timezone.utc),
    )
    db.add(session)
    db.flush()

    created_collections: list[Collection] = []
    for store, membership_id, amt, pay_method, remarks, client_tx_id in validated:
        coll = Collection(
            organization_id=current_user.organization_id,
            session_id=session.id,
            store_id=store.id,
            membership_id=membership_id,
            agent_id=current_user.id,
            client_transaction_id=client_tx_id,
            amount=amt,
            payment_method=pay_method,
            source="voice",
            collection_date=coll_date,
            remarks=remarks,
            status="confirmed",
        )
        created_collections.append(coll)

    db.add_all(created_collections)
    db.flush()

    for coll in created_collections:
        post_collection_ledger_entry(db, collection=coll, actor_user_id=current_user.id)

    if body.transcript_text and body.transcript_text.strip():
        expires_at = datetime.now(timezone.utc) + timedelta(days=cfg.transcript_retention_days)
        db.add(
            VoiceTranscript(
                organization_id=current_user.organization_id,
                session_id=session.id,
                transcript_text=body.transcript_text.strip(),
                source=body.source,
                expires_at=expires_at,
            )
        )

    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="collection.voice_batch_confirmed",
        entity_type="collection_session",
        entity_id=str(session.id),
        details={"entry_count": len(created_collections), "total_amount": str(total_amount)},
    )
    db.commit()

    return {
        "duplicate": False,
        "session_id": str(session.id),
        "total_amount": str(total_amount),
        "entry_count": len(created_collections),
        "collections": [_serialize_collection(c) for c in created_collections],
    }


@router.get("/collections")
def list_collections(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    store_id: Optional[uuid.UUID] = None,
    agent_id: Optional[uuid.UUID] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(Collection).where(Collection.organization_id == current_user.organization_id)
    if current_user.role.name != "admin":
        stmt = stmt.where(Collection.agent_id == current_user.id)
    elif agent_id:
        stmt = stmt.where(Collection.agent_id == agent_id)

    if date_from:
        stmt = stmt.where(Collection.collection_date >= date_from)
    if date_to:
        stmt = stmt.where(Collection.collection_date <= date_to)
    if store_id:
        stmt = stmt.where(Collection.store_id == store_id)
    if status_filter:
        stmt = stmt.where(Collection.status == status_filter)

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total_count = int(db.scalar(count_stmt) or 0)

    confirmed_subq = stmt.where(Collection.status == "confirmed").subquery()
    total_sum_stmt = select(func.coalesce(func.sum(confirmed_subq.c.amount), 0))
    confirmed_total = to_money(db.scalar(total_sum_stmt) or 0)

    rows = db.scalars(
        stmt.order_by(Collection.collection_date.desc(), Collection.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return {
        "collections": [_serialize_collection(c) for c in rows],
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total_count,
        },
        "confirmed_total": str(confirmed_total),
    }


@router.get("/ledger/store/{store_id}")
def get_store_ledger_statement(
    store_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    store = _assert_store_authorized(db, current_user, store_id)
    balance = compute_store_balance(db, current_user.organization_id, store.id)

    entries = db.scalars(
        select(LedgerEntry)
        .where(
            LedgerEntry.organization_id == current_user.organization_id,
            LedgerEntry.store_id == store.id,
        )
        .order_by(LedgerEntry.entry_date.asc(), LedgerEntry.created_at.asc())
    ).all()

    running = Decimal("0.00")
    statement = []
    for e in entries:
        amt = to_money(e.amount)
        running = running + amt if e.direction == "debit" else running - amt
        statement.append(
            {
                "id": str(e.id),
                "entry_date": e.entry_date.isoformat(),
                "entry_type": e.entry_type,
                "direction": e.direction,
                "amount": str(amt),
                "running_balance": str(running),
                "description": e.description,
                "collection_id": str(e.collection_id) if e.collection_id else None,
            }
        )

    return {
        "store": {"id": str(store.id), "store_code": store.store_code, "name": store.name},
        "balance": {k: str(v) for k, v in balance.items()},
        "entries": statement,
    }


@router.post("/correction-requests", status_code=status.HTTP_201_CREATED)
def submit_correction_request(
    body: CreateCorrectionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    coll = db.scalar(
        select(Collection).where(
            Collection.id == body.collection_id,
            Collection.organization_id == current_user.organization_id,
        )
    )
    if coll is None:
        raise HTTPException(status_code=404, detail="Collection not found.")
    if coll.status == "reversed":
        raise HTTPException(status_code=400, detail="This collection has already been reversed.")
    if current_user.role.name != "admin" and coll.agent_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only request corrections for your own collections.")

    req_type = body.request_type.strip().lower()
    if req_type not in {"correct", "reverse"}:
        raise HTTPException(status_code=400, detail="request_type must be 'correct' or 'reverse'.")
    if req_type == "correct" and body.proposed_amount is None and body.proposed_store_id is None:
        raise HTTPException(status_code=400, detail="Provide proposed_amount or proposed_store_id for a correction.")

    req = CorrectionRequest(
        organization_id=current_user.organization_id,
        collection_id=coll.id,
        requested_by=current_user.id,
        request_type=req_type,
        proposed_amount=to_money(body.proposed_amount) if body.proposed_amount is not None else None,
        proposed_store_id=body.proposed_store_id,
        reason=body.reason.strip(),
    )
    db.add(req)
    db.flush()
    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="correction_request.submitted",
        entity_type="correction_request",
        entity_id=str(req.id),
        details={"collection_id": str(coll.id), "request_type": req_type},
    )
    db.commit()
    return {"request_id": str(req.id), "status": req.status}


@router.get("/correction-requests")
def list_correction_requests(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(CorrectionRequest).where(
        CorrectionRequest.organization_id == current_user.organization_id
    )
    if current_user.role.name != "admin":
        stmt = stmt.where(CorrectionRequest.requested_by == current_user.id)
    if status_filter:
        stmt = stmt.where(CorrectionRequest.status == status_filter)
    rows = db.scalars(stmt.order_by(CorrectionRequest.created_at.desc())).all()

    return {
        "requests": [
            {
                "id": str(r.id),
                "collection_id": str(r.collection_id),
                "request_type": r.request_type,
                "proposed_amount": str(r.proposed_amount) if r.proposed_amount is not None else None,
                "proposed_store_id": str(r.proposed_store_id) if r.proposed_store_id else None,
                "reason": r.reason,
                "status": r.status,
                "review_notes": r.review_notes,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.post("/correction-requests/{request_id}/review")
def review_correction_request(
    request_id: uuid.UUID,
    body: ReviewCorrectionRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    req = db.scalar(
        select(CorrectionRequest).where(
            CorrectionRequest.id == request_id,
            CorrectionRequest.organization_id == current_user.organization_id,
        )
    )
    if req is None:
        raise HTTPException(status_code=404, detail="Correction request not found.")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="Correction request has already been reviewed.")

    decision = body.decision.strip().lower()
    if decision not in {"approve", "reject"}:
        raise HTTPException(status_code=400, detail="Decision must be 'approve' or 'reject'.")

    req.reviewed_by = current_user.id
    req.reviewed_at = datetime.now(timezone.utc)
    req.review_notes = body.review_notes

    if decision == "reject":
        req.status = "rejected"
        record_audit(
            db,
            organization_id=current_user.organization_id,
            actor_user_id=current_user.id,
            action="correction_request.rejected",
            entity_type="correction_request",
            entity_id=str(req.id),
            details={"notes": body.review_notes},
        )
        db.commit()
        return {"status": "rejected", "request_id": str(req.id)}

    original = db.scalar(
        select(Collection).where(
            Collection.id == req.collection_id,
            Collection.organization_id == current_user.organization_id,
        )
    )
    if original is None or original.status == "reversed":
        raise HTTPException(status_code=400, detail="Original collection cannot be reversed.")

    replacement: Optional[Collection] = None
    if req.request_type == "correct":
        new_store_id = req.proposed_store_id or original.store_id
        new_amount = req.proposed_amount or original.amount
        replacement = Collection(
            organization_id=original.organization_id,
            session_id=original.session_id,
            store_id=new_store_id,
            membership_id=original.membership_id if new_store_id == original.store_id else None,
            agent_id=original.agent_id,
            client_transaction_id=f"rep_{uuid.uuid4().hex[:14]}",
            amount=to_money(new_amount),
            payment_method=original.payment_method,
            source=original.source,
            collection_date=original.collection_date,
            remarks=f"Correction of {original.id}: {req.reason}",
            status="confirmed",
            replaces_collection_id=original.id,
        )
        db.add(replacement)
        db.flush()

    reversal = reverse_collection_atomic(
        db,
        original=original,
        approved_by=current_user.id,
        reason=req.reason,
        replacement=replacement,
        reversal_date=date.today(),
    )
    req.status = "approved"
    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="correction_request.approved",
        entity_type="transaction_reversal",
        entity_id=str(reversal.id),
        details={
            "original_collection_id": str(original.id),
            "replacement_collection_id": str(replacement.id) if replacement else None,
            "reversed_amount": str(original.amount),
        },
    )
    db.commit()
    return {
        "status": "approved",
        "reversal_id": str(reversal.id),
        "replacement_collection_id": str(replacement.id) if replacement else None,
    }


def _serialize_collection(c: Collection) -> dict:
    return {
        "id": str(c.id),
        "store_id": str(c.store_id),
        "store_name": c.store.name,
        "store_code": c.store.store_code,
        "store_section": c.store.section,
        "membership_id": str(c.membership_id) if c.membership_id else None,
        "plan_name": c.membership.chit_plan.name if c.membership else None,
        "agent_id": str(c.agent_id),
        "agent_name": c.agent.full_name,
        "client_transaction_id": c.client_transaction_id,
        "amount": str(to_money(c.amount)),
        "payment_method": c.payment_method,
        "source": c.source,
        "collection_date": c.collection_date.isoformat(),
        "remarks": c.remarks,
        "status": c.status,
        "created_at": c.created_at.isoformat(),
    }
