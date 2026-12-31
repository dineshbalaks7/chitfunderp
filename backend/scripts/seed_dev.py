"""Development-only database seed script for Sivalingam Chit Funds ERP.

NEVER runs automatically. Run manually during local development:
    python scripts/seed_dev.py

You may supply passwords via env vars DEV_ADMIN_PASSWORD / DEV_AGENT_PASSWORD;
otherwise random one-time passwords are generated and printed to the console.
"""

from __future__ import annotations

import os
import secrets
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.db_models import (
    ChitMembership,
    ChitPlan,
    InstallmentSchedule,
    LedgerEntry,
    Organization,
    OrganizationSettings,
    Role,
    Store,
    StoreAlias,
    StoreAssignment,
    User,
)
from app.security import hash_password
from app.store_registry import normalize_text


SAMPLE_STORES = [
    ("STR-001", "AK Commission", "A. Karthik", "9840000001", ["AK", "A K", "ஏ கே", "ஏகே"]),
    ("STR-002", "Muthu Stores", "Muthuvel", "9840000002", ["Muthu", "முத்து"]),
    ("STR-003", "Arun Traders", "Arunkumar", "9840000003", ["Arun", "அருண்"]),
    ("STR-004", "Raja Stores", "Rajasekar", "9840000004", ["Raja", "ராஜா"]),
    ("STR-005", "Kumar Stores", "Suresh Kumar", "9840000005", ["Kumar", "குமார்"]),
    ("STR-006", "SK Enterprises", "S. Kathir", "9840000006", ["SK", "S K", "எஸ் கே", "எஸ்கே"]),
]


def main() -> None:
    if engine is None or SessionLocal is None:
        raise SystemExit("DATABASE_URL is not configured.")

    db = SessionLocal()
    try:
        # Ensure roles exist
        roles: dict[str, Role] = {}
        for r_name, desc in [("admin", "Organization Administrator"), ("agent", "Collection Agent")]:
            role = db.scalar(select(Role).where(Role.name == r_name))
            if role is None:
                role = Role(name=r_name, description=desc)
                db.add(role)
                db.flush()
            roles[r_name] = role

        # Ensure dev organization exists
        org = db.scalar(select(Organization).where(Organization.code == "SIVALINGAM"))
        if org is None:
            org = Organization(name="Sivalingam Chit Funds", code="SIVALINGAM")
            db.add(org)
            db.flush()

        if db.scalar(select(OrganizationSettings).where(OrganizationSettings.organization_id == org.id)) is None:
            db.add(OrganizationSettings(organization_id=org.id, brand_display_name="Sivalingam Chit Funds"))

        # Ensure dev admin & agent users exist
        admin_email = os.getenv("DEV_ADMIN_EMAIL", "admin@sivalingam.local")
        agent_email = os.getenv("DEV_AGENT_EMAIL", "agent@sivalingam.local")
        admin_pw = os.getenv("DEV_ADMIN_PASSWORD") or secrets.token_urlsafe(12)
        agent_pw = os.getenv("DEV_AGENT_PASSWORD") or secrets.token_urlsafe(12)

        admin = db.scalar(select(User).where(User.organization_id == org.id, User.email == admin_email))
        created_creds: list[str] = []
        if admin is None:
            admin = User(
                organization_id=org.id,
                role_id=roles["admin"].id,
                full_name="Sivalingam Admin",
                email=admin_email,
                phone="9840000000",
                password_hash=hash_password(admin_pw),
            )
            db.add(admin)
            db.flush()
            created_creds.append(f"ADMIN  | {admin_email} | {admin_pw}")

        agent = db.scalar(select(User).where(User.organization_id == org.id, User.email == agent_email))
        if agent is None:
            agent = User(
                organization_id=org.id,
                role_id=roles["agent"].id,
                full_name="Field Collector 1",
                email=agent_email,
                phone="9840000099",
                password_hash=hash_password(agent_pw),
            )
            db.add(agent)
            db.flush()
            created_creds.append(f"AGENT  | {agent_email} | {agent_pw}")

        # Seed stores, aliases, and agent assignments
        seeded_stores: list[Store] = []
        for code, name, owner, mobile, aliases in SAMPLE_STORES:
            store = db.scalar(
                select(Store).where(Store.organization_id == org.id, Store.store_code == code)
            )
            if store is None:
                store = Store(
                    organization_id=org.id,
                    store_code=code,
                    name=name,
                    owner_name=owner,
                    mobile_number=mobile,
                    address="Main Bazaar, Tamil Nadu",
                    collection_frequency="daily",
                )
                db.add(store)
                db.flush()

            for alias in aliases:
                norm = normalize_text(alias)
                exists = db.scalar(
                    select(StoreAlias).where(
                        StoreAlias.organization_id == org.id,
                        StoreAlias.normalized_alias == norm,
                    )
                )
                if exists is None:
                    db.add(
                        StoreAlias(
                            organization_id=org.id,
                            store_id=store.id,
                            alias=alias,
                            normalized_alias=norm,
                        )
                    )

            assigned = db.scalar(
                select(StoreAssignment).where(
                    StoreAssignment.organization_id == org.id,
                    StoreAssignment.store_id == store.id,
                    StoreAssignment.agent_id == agent.id,
                )
            )
            if assigned is None:
                db.add(
                    StoreAssignment(
                        organization_id=org.id,
                        store_id=store.id,
                        agent_id=agent.id,
                    )
                )
            seeded_stores.append(store)

        # Seed a sample daily chit plan & memberships with 10-day schedule
        today = date.today()
        plan = db.scalar(
            select(ChitPlan).where(ChitPlan.organization_id == org.id, ChitPlan.name == "Daily 50000 Plan")
        )
        if plan is None:
            plan = ChitPlan(
                organization_id=org.id,
                name="Daily 50000 Plan",
                chit_value=Decimal("50000.00"),
                installment_amount=Decimal("500.00"),
                collection_frequency="daily",
                duration_count=100,
                start_date=today,
                end_date=today + timedelta(days=99),
            )
            db.add(plan)
            db.flush()

            for store in seeded_stores:
                mem = ChitMembership(
                    organization_id=org.id,
                    chit_plan_id=plan.id,
                    store_id=store.id,
                    member_label="Primary",
                    is_default_for_store=True,
                    joined_at=today,
                )
                db.add(mem)
                db.flush()

                # Create first 10 daily expected installments & corresponding ledger debits
                for day_idx in range(10):
                    due = today + timedelta(days=day_idx)
                    sched = InstallmentSchedule(
                        organization_id=org.id,
                        membership_id=mem.id,
                        store_id=store.id,
                        installment_no=day_idx + 1,
                        due_date=due,
                        expected_amount=Decimal("500.00"),
                    )
                    db.add(sched)
                    db.flush()
                    db.add(
                        LedgerEntry(
                            organization_id=org.id,
                            store_id=store.id,
                            membership_id=mem.id,
                            schedule_id=sched.id,
                            entry_type="expected_installment",
                            direction="debit",
                            amount=Decimal("500.00"),
                            entry_date=due,
                            description=f"{plan.name} — Installment #{day_idx + 1}",
                            created_by=admin.id,
                        )
                    )

        db.commit()
        print("Dev seed completed successfully for organization: Sivalingam Chit Funds")
        if created_creds:
            print("Generated DEV-ONLY accounts (save these now):")
            for line in created_creds:
                print(f"  {line}")
        else:
            print("Existing dev accounts retained.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
