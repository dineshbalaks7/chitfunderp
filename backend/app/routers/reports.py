"""Financial reports with filters, pagination, Excel (OpenPyXL), and PDF (ReportLab) exports."""

from __future__ import annotations

import io
import uuid
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.db_models import (
    ChitMembership,
    ChitPlan,
    Collection,
    InstallmentSchedule,
    LedgerEntry,
    OrganizationSettings,
    Store,
    TransactionReversal,
    User,
)
from app.ledger import ZERO, to_money
from app.security import get_current_user, require_roles

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _brand_name(db: Session, user: User) -> str:
    cfg = db.scalar(
        select(OrganizationSettings).where(
            OrganizationSettings.organization_id == user.organization_id
        )
    )
    return cfg.brand_display_name if cfg else user.organization.name


def _query_collections_for_report(
    db: Session,
    user: User,
    date_from: Optional[date],
    date_to: Optional[date],
    store_id: Optional[uuid.UUID],
    agent_id: Optional[uuid.UUID],
) -> list[Collection]:
    stmt = select(Collection).where(Collection.organization_id == user.organization_id)
    if user.role.name != "admin":
        stmt = stmt.where(Collection.agent_id == user.id)
    elif agent_id:
        stmt = stmt.where(Collection.agent_id == agent_id)
    if date_from:
        stmt = stmt.where(Collection.collection_date >= date_from)
    if date_to:
        stmt = stmt.where(Collection.collection_date <= date_to)
    if store_id:
        stmt = stmt.where(Collection.store_id == store_id)
    return list(
        db.scalars(stmt.order_by(Collection.collection_date.asc(), Collection.created_at.asc())).all()
    )


@router.get("/collections")
def collections_report(
    report_type: str = Query(default="daily"),  # daily | monthly | store | collector | reversals
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    store_id: Optional[uuid.UUID] = None,
    agent_id: Optional[uuid.UUID] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = _query_collections_for_report(db, current_user, date_from, date_to, store_id, agent_id)
    confirmed_total = sum((to_money(r.amount) for r in rows if r.status == "confirmed"), Decimal("0.00"))
    reversed_total = sum((to_money(r.amount) for r in rows if r.status == "reversed"), Decimal("0.00"))

    return {
        "report_type": report_type,
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "confirmed_total": str(confirmed_total),
        "reversed_total": str(reversed_total),
        "entry_count": len(rows),
        "rows": [
            {
                "id": str(r.id),
                "date": r.collection_date.isoformat(),
                "store_code": r.store.store_code,
                "store_name": r.store.name,
                "store_section": r.store.section,
                "agent_name": r.agent.full_name,
                "payment_method": r.payment_method,
                "source": r.source,
                "status": r.status,
                "amount": str(to_money(r.amount)),
            }
            for r in rows
        ],
    }


@router.get("/pending-installments")
def pending_installments_report(
    date_to: Optional[date] = None,
    store_id: Optional[uuid.UUID] = None,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    cutoff = date_to or date.today()
    stmt = select(InstallmentSchedule).where(
        InstallmentSchedule.organization_id == current_user.organization_id,
        InstallmentSchedule.status.in_(["pending", "partial"]),
        InstallmentSchedule.due_date <= cutoff,
    )
    if store_id:
        stmt = stmt.where(InstallmentSchedule.store_id == store_id)
    schedules = db.scalars(stmt.order_by(InstallmentSchedule.due_date.asc())).all()

    store_map = {
        s.id: s.name
        for s in db.scalars(
            select(Store).where(Store.organization_id == current_user.organization_id)
        ).all()
    }
    total_due = Decimal("0.00")
    out = []
    for sch in schedules:
        due = to_money(sch.expected_amount) - to_money(sch.paid_amount)
        total_due += due
        out.append(
            {
                "schedule_id": str(sch.id),
                "store_name": store_map.get(sch.store_id, ""),
                "installment_no": sch.installment_no,
                "due_date": sch.due_date.isoformat(),
                "expected_amount": str(to_money(sch.expected_amount)),
                "paid_amount": str(to_money(sch.paid_amount)),
                "pending_amount": str(due),
                "status": sch.status,
            }
        )
    return {"total_pending": str(total_due), "rows": out}


@router.get("/chit-summary")
def chit_plan_summary_report(
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    plans = db.scalars(
        select(ChitPlan).where(ChitPlan.organization_id == current_user.organization_id)
    ).all()
    if not plans:
        return {"rows": []}

    plan_ids = [p.id for p in plans]
    cnt_rows = db.execute(
        select(ChitMembership.chit_plan_id, func.count(ChitMembership.id))
        .where(
            ChitMembership.organization_id == current_user.organization_id,
            ChitMembership.chit_plan_id.in_(plan_ids),
        )
        .group_by(ChitMembership.chit_plan_id)
    ).all()
    member_counts = {pid: int(cnt) for pid, cnt in cnt_rows}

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

    rows = []
    for p in plans:
        b = bal_map[p.id]
        rows.append(
            {
                "plan_id": str(p.id),
                "plan_name": p.name,
                "chit_value": str(to_money(p.chit_value)),
                "members": member_counts.get(p.id, 0),
                "expected": str(b["expected"]),
                "collected": str(b["credits"] - b["reversals"]),
                "remaining": str(b["debits"] - b["credits"]),
            }
        )
    return {"rows": rows}


@router.get("/export/excel")
def export_collections_excel(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    store_id: Optional[uuid.UUID] = None,
    agent_id: Optional[uuid.UUID] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = _query_collections_for_report(db, current_user, date_from, date_to, store_id, agent_id)
    brand = _brand_name(db, current_user)
    confirmed_total = sum((to_money(r.amount) for r in rows if r.status == "confirmed"), Decimal("0.00"))

    wb = Workbook()
    ws = wb.active
    ws.title = "Collections"

    # Brand header
    ws.merge_cells("A1:G1")
    title_cell = ws["A1"]
    title_cell.value = f"{brand} — Collection Report"
    title_cell.font = Font(size=14, bold=True, color="0F172A")
    title_cell.alignment = Alignment(horizontal="left")

    period = f"Period: {date_from or 'All'} to {date_to or 'All'}"
    ws.merge_cells("A2:G2")
    ws["A2"].value = period
    ws["A2"].font = Font(size=10, italic=True, color="475569")

    headers = ["Date", "Store Code", "Store Name", "Collector", "Method", "Status", "Amount (INR)"]
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col_idx, value=h)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="right" if col_idx == 7 else "left")

    row_num = 5
    for r in rows:
        ws.cell(row=row_num, column=1, value=r.collection_date.isoformat())
        ws.cell(row=row_num, column=2, value=r.store.store_code)
        ws.cell(row=row_num, column=3, value=r.store.name)
        ws.cell(row=row_num, column=4, value=r.agent.full_name)
        ws.cell(row=row_num, column=5, value=r.payment_method.upper())
        ws.cell(row=row_num, column=6, value=r.status.upper())
        amt_cell = ws.cell(row=row_num, column=7, value=float(to_money(r.amount)))
        amt_cell.number_format = "#,##0.00"
        row_num += 1

    ws.cell(row=row_num + 1, column=6, value="Confirmed Total").font = Font(bold=True)
    tot_cell = ws.cell(row=row_num + 1, column=7, value=float(confirmed_total))
    tot_cell.font = Font(bold=True)
    tot_cell.number_format = "#,##0.00"

    widths = [14, 14, 24, 20, 12, 14, 16]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="sivalingam-collection-report.xlsx"'},
    )


@router.get("/export/pdf")
def export_collections_pdf(
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    store_id: Optional[uuid.UUID] = None,
    agent_id: Optional[uuid.UUID] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = _query_collections_for_report(db, current_user, date_from, date_to, store_id, agent_id)
    brand = _brand_name(db, current_user)
    confirmed_total = sum((to_money(r.amount) for r in rows if r.status == "confirmed"), Decimal("0.00"))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=32, rightMargin=32, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f"<b>{brand}</b>", styles["Title"]),
        Paragraph(f"Collection Report · Period: {date_from or 'All'} to {date_to or 'All'}", styles["Normal"]),
        Spacer(1, 14),
    ]

    table_data = [["Date", "Code", "Store Name", "Collector", "Method", "Status", "Amount (INR)"]]
    for r in rows:
        table_data.append(
            [
                r.collection_date.isoformat(),
                r.store.store_code,
                r.store.name,
                r.agent.full_name,
                r.payment_method.upper(),
                r.status.upper(),
                f"{to_money(r.amount):,.2f}",
            ]
        )
    table_data.append(["", "", "", "", "", "Total", f"{confirmed_total:,.2f}"])

    tbl = Table(table_data, repeatRows=1, colWidths=[64, 52, 120, 92, 52, 60, 74])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (-1, 0), (-1, -1), "RIGHT"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#F8FAFC")]),
                ("GRID", (0, 0), (-1, -2), 0.25, colors.HexColor("#CBD5E1")),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("LINEABOVE", (0, -1), (-1, -1), 1, colors.HexColor("#0F172A")),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(tbl)
    doc.build(elements)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="sivalingam-collection-report.pdf"'},
    )
