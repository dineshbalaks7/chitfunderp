"""Atomic financial ledger service using Decimal arithmetic only.

Conventions:
- debit  (+): increases amount due (expected_installment, reversal of a prior payment)
- credit (-): decreases amount due (collection_payment, replacement_payment)
- outstanding_balance = SUM(debits) - SUM(credits)
- Confirmed collections and ledger entries are NEVER deleted or overwritten.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db_models import (
    Collection,
    InstallmentSchedule,
    LedgerEntry,
    TransactionReversal,
)

ZERO = Decimal("0.00")


def to_money(value: Decimal | int | str) -> Decimal:
    """Quantize a monetary value strictly to 2 decimal places using Decimal."""
    dec = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return dec


def compute_store_balance(
    db: Session,
    organization_id: uuid.UUID,
    store_id: uuid.UUID,
) -> dict[str, Decimal]:
    """Derive expected, collected (net of reversals), and outstanding balance from ledger_entries."""
    rows = db.execute(
        select(LedgerEntry.entry_type, LedgerEntry.direction, func.coalesce(func.sum(LedgerEntry.amount), 0))
        .where(
            LedgerEntry.organization_id == organization_id,
            LedgerEntry.store_id == store_id,
        )
        .group_by(LedgerEntry.entry_type, LedgerEntry.direction)
    ).all()

    total_debits = ZERO
    total_credits = ZERO
    total_expected = ZERO
    total_reversals = ZERO

    for entry_type, direction, raw_sum in rows:
        amt = to_money(raw_sum)
        if direction == "debit":
            total_debits += amt
            if entry_type == "expected_installment":
                total_expected += amt
            elif entry_type == "reversal":
                total_reversals += amt
        elif direction == "credit":
            total_credits += amt

    net_collected = total_credits - total_reversals
    outstanding = total_debits - total_credits
    return {
        "expected": total_expected,
        "collected": net_collected,
        "reversals": total_reversals,
        "outstanding": outstanding,
    }


def compute_membership_balance(
    db: Session,
    organization_id: uuid.UUID,
    membership_id: uuid.UUID,
) -> dict[str, Decimal]:
    rows = db.execute(
        select(LedgerEntry.entry_type, LedgerEntry.direction, func.coalesce(func.sum(LedgerEntry.amount), 0))
        .where(
            LedgerEntry.organization_id == organization_id,
            LedgerEntry.membership_id == membership_id,
        )
        .group_by(LedgerEntry.entry_type, LedgerEntry.direction)
    ).all()

    debits = ZERO
    credits = ZERO
    expected = ZERO
    reversals = ZERO
    for entry_type, direction, raw_sum in rows:
        amt = to_money(raw_sum)
        if direction == "debit":
            debits += amt
            if entry_type == "expected_installment":
                expected += amt
            elif entry_type == "reversal":
                reversals += amt
        else:
            credits += amt
    return {
        "expected": expected,
        "collected": credits - reversals,
        "outstanding": debits - credits,
    }


def allocate_payment_to_schedules(
    db: Session,
    *,
    organization_id: uuid.UUID,
    membership_id: Optional[uuid.UUID],
    amount: Decimal,
) -> list[tuple[uuid.UUID, Decimal]]:
    """Allocate a payment FIFO across pending/partial installment schedules for a membership."""
    if membership_id is None:
        return []

    remaining = to_money(amount)
    if remaining <= ZERO:
        return []

    schedules = db.scalars(
        select(InstallmentSchedule)
        .where(
            InstallmentSchedule.organization_id == organization_id,
            InstallmentSchedule.membership_id == membership_id,
            InstallmentSchedule.status.in_(["pending", "partial"]),
        )
        .order_by(InstallmentSchedule.due_date.asc(), InstallmentSchedule.installment_no.asc())
    ).all()

    allocations: list[tuple[uuid.UUID, Decimal]] = []
    for sched in schedules:
        if remaining <= ZERO:
            break
        due_left = to_money(sched.expected_amount) - to_money(sched.paid_amount)
        if due_left <= ZERO:
            continue
        applied = min(remaining, due_left)
        sched.paid_amount = to_money(sched.paid_amount) + applied
        if sched.paid_amount >= to_money(sched.expected_amount):
            sched.status = "paid"
        else:
            sched.status = "partial"
        allocations.append((sched.id, applied))
        remaining -= applied

    return allocations


def post_collection_ledger_entry(
    db: Session,
    *,
    collection: Collection,
    actor_user_id: uuid.UUID,
    entry_type: str = "collection_payment",
    description: Optional[str] = None,
) -> LedgerEntry:
    """Create the credit ledger entry and allocate to installment schedules atomically."""
    allocate_payment_to_schedules(
        db,
        organization_id=collection.organization_id,
        membership_id=collection.membership_id,
        amount=to_money(collection.amount),
    )

    desc = description or f"{collection.source.title()} collection ({collection.payment_method})"
    entry = LedgerEntry(
        organization_id=collection.organization_id,
        store_id=collection.store_id,
        membership_id=collection.membership_id,
        collection_id=collection.id,
        entry_type=entry_type,
        direction="credit",
        amount=to_money(collection.amount),
        entry_date=collection.collection_date,
        description=desc,
        created_by=actor_user_id,
    )
    db.add(entry)
    return entry


def reverse_collection_atomic(
    db: Session,
    *,
    original: Collection,
    approved_by: uuid.UUID,
    reason: str,
    replacement: Optional[Collection] = None,
    reversal_date: Optional[date] = None,
) -> TransactionReversal:
    """Mark original collection as reversed, post offsetting debit ledger entry, and link replacement."""
    if original.status == "reversed":
        raise ValueError("Collection is already reversed.")

    original.status = "reversed"
    amt = to_money(original.amount)
    eff_date = reversal_date or original.collection_date

    # Offsetting debit entry in ledger
    rev_entry = LedgerEntry(
        organization_id=original.organization_id,
        store_id=original.store_id,
        membership_id=original.membership_id,
        collection_id=original.id,
        entry_type="reversal",
        direction="debit",
        amount=amt,
        entry_date=eff_date,
        description=f"Reversal: {reason[:180]}",
        created_by=approved_by,
    )
    db.add(rev_entry)

    # Roll back paid_amount on installment schedules LIFO if linked to a membership
    if original.membership_id is not None:
        to_undo = amt
        schedules = db.scalars(
            select(InstallmentSchedule)
            .where(
                InstallmentSchedule.organization_id == original.organization_id,
                InstallmentSchedule.membership_id == original.membership_id,
                InstallmentSchedule.paid_amount > 0,
            )
            .order_by(InstallmentSchedule.due_date.desc(), InstallmentSchedule.installment_no.desc())
        ).all()
        for sched in schedules:
            if to_undo <= ZERO:
                break
            paid = to_money(sched.paid_amount)
            deduct = min(to_undo, paid)
            sched.paid_amount = paid - deduct
            sched.status = "pending" if sched.paid_amount <= ZERO else "partial"
            to_undo -= deduct

    reversal = TransactionReversal(
        organization_id=original.organization_id,
        original_collection_id=original.id,
        replacement_collection_id=replacement.id if replacement is not None else None,
        reversed_amount=amt,
        reason=reason,
        approved_by=approved_by,
    )
    db.add(reversal)

    if replacement is not None:
        post_collection_ledger_entry(
            db,
            collection=replacement,
            actor_user_id=approved_by,
            entry_type="replacement_payment",
            description=f"Replacement for reversed collection: {reason[:150]}",
        )

    return reversal
