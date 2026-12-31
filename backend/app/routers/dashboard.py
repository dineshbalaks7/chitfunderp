"""Dashboard analytics derived strictly from live database records."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.db_models import (
    ChitMembership,
    Collection,
    InstallmentSchedule,
    LedgerEntry,
    Store,
    StoreAssignment,
    User,
)
from app.ledger import to_money
from app.security import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def get_dashboard(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    org_id = current_user.organization_id
    today = date.today()
    is_admin = current_user.role.name == "admin"

    # Active stores scope
    store_stmt = select(Store.id).where(Store.organization_id == org_id, Store.is_active.is_(True))
    if not is_admin:
        store_stmt = store_stmt.where(
            Store.id.in_(
                select(StoreAssignment.store_id).where(
                    StoreAssignment.organization_id == org_id,
                    StoreAssignment.agent_id == current_user.id,
                    StoreAssignment.is_active.is_(True),
                )
            )
        )
    active_store_ids = list(db.scalars(store_stmt).all())
    active_stores_count = len(active_store_ids)

    # Combine today's total + distinct collected store count into 1 query
    today_agg_stmt = select(
        func.coalesce(func.sum(Collection.amount), 0),
        func.count(func.distinct(Collection.store_id)),
    ).where(
        Collection.organization_id == org_id,
        Collection.collection_date == today,
        Collection.status == "confirmed",
    )
    if not is_admin:
        today_agg_stmt = today_agg_stmt.where(Collection.agent_id == current_user.id)

    raw_today_sum, raw_collected_cnt = db.execute(today_agg_stmt).one()
    todays_total = to_money(raw_today_sum or 0)
    stores_collected_today = int(raw_collected_cnt or 0)
    stores_pending_today = max(0, active_stores_count - stores_collected_today)

    # Expected today from installment schedules
    expected_today = Decimal("0.00")
    if active_store_ids:
        expected_today = to_money(
            db.scalar(
                select(func.coalesce(func.sum(InstallmentSchedule.expected_amount), 0)).where(
                    InstallmentSchedule.organization_id == org_id,
                    InstallmentSchedule.due_date == today,
                    InstallmentSchedule.store_id.in_(active_store_ids),
                )
            )
            or 0
        )

    # Total outstanding balance derived in 1 GROUP BY direction query
    outstanding = Decimal("0.00")
    if active_store_ids:
        led_rows = db.execute(
            select(LedgerEntry.direction, func.coalesce(func.sum(LedgerEntry.amount), 0))
            .where(
                LedgerEntry.organization_id == org_id,
                LedgerEntry.store_id.in_(active_store_ids),
            )
            .group_by(LedgerEntry.direction)
        ).all()
        debits = Decimal("0.00")
        credits = Decimal("0.00")
        for direction, raw_sum in led_rows:
            if direction == "debit":
                debits += to_money(raw_sum)
            else:
                credits += to_money(raw_sum)
        outstanding = debits - credits

    active_memberships = 0
    if active_store_ids:
        active_memberships = int(
            db.scalar(
                select(func.count(ChitMembership.id)).where(
                    ChitMembership.organization_id == org_id,
                    ChitMembership.status == "active",
                    ChitMembership.store_id.in_(active_store_ids),
                )
            )
            or 0
        )

    # Collector-wise performance (today)
    perf_stmt = (
        select(
            User.id,
            User.full_name,
            func.count(Collection.id),
            func.coalesce(func.sum(Collection.amount), 0),
        )
        .join(Collection, Collection.agent_id == User.id)
        .where(
            Collection.organization_id == org_id,
            Collection.collection_date == today,
            Collection.status == "confirmed",
        )
        .group_by(User.id, User.full_name)
    )
    if not is_admin:
        perf_stmt = perf_stmt.where(User.id == current_user.id)
    collector_perf = [
        {
            "agent_id": str(aid),
            "agent_name": name,
            "entry_count": int(cnt),
            "total_amount": str(to_money(amt)),
        }
        for aid, name, cnt, amt in db.execute(perf_stmt).all()
    ]

    # 7-day collection trend
    start_trend = today - timedelta(days=6)
    trend_stmt = (
        select(Collection.collection_date, func.coalesce(func.sum(Collection.amount), 0))
        .where(
            Collection.organization_id == org_id,
            Collection.collection_date >= start_trend,
            Collection.collection_date <= today,
            Collection.status == "confirmed",
        )
        .group_by(Collection.collection_date)
    )
    if not is_admin:
        trend_stmt = trend_stmt.where(Collection.agent_id == current_user.id)
    trend_map = {d: to_money(a) for d, a in db.execute(trend_stmt).all()}
    daily_trend = [
        {
            "date": (start_trend + timedelta(days=i)).isoformat(),
            "amount": str(trend_map.get(start_trend + timedelta(days=i), Decimal("0.00"))),
        }
        for i in range(7)
    ]

    # Recent transactions
    recent_stmt = select(Collection).where(Collection.organization_id == org_id)
    if not is_admin:
        recent_stmt = recent_stmt.where(Collection.agent_id == current_user.id)
    recent_rows = db.scalars(
        recent_stmt.order_by(Collection.created_at.desc()).limit(10)
    ).all()

    return {
        "kpis": {
            "todays_total": str(todays_total),
            "expected_today": str(expected_today),
            "outstanding_total": str(outstanding),
            "active_stores": active_stores_count,
            "stores_collected_today": stores_collected_today,
            "stores_pending_today": stores_pending_today,
            "active_memberships": active_memberships,
        },
        "collector_performance": collector_perf,
        "daily_trend": daily_trend,
        "recent_transactions": [
            {
                "id": str(c.id),
                "store_name": c.store.name,
                "store_section": c.store.section,
                "agent_name": c.agent.full_name,
                "amount": str(to_money(c.amount)),
                "payment_method": c.payment_method,
                "source": c.source,
                "status": c.status,
                "collection_date": c.collection_date.isoformat(),
                "created_at": c.created_at.isoformat(),
            }
            for c in recent_rows
        ],
    }
