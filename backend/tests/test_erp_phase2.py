"""Comprehensive automated tests for Phase 2 Sivalingam Chit Funds ERP.

Runs against an isolated in-memory SQLite database to avoid mutating Neon Postgres
and mocks no external STT calls (no API cost).
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.db_models import (
    Organization,
    OrganizationSettings,
    Role,
    User,
)
from app.main import app
from app.security import hash_password


@pytest.fixture()
def erp_client():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)

    # Seed two isolated organizations with admin + agent roles
    with TestSession() as db:
        admin_role = Role(name="admin", description="Admin")
        agent_role = Role(name="agent", description="Agent")
        db.add_all([admin_role, agent_role])
        db.flush()

        org_a = Organization(name="Sivalingam Chit Funds", code="ORG_A")
        org_b = Organization(name="Other Chit Funds", code="ORG_B")
        db.add_all([org_a, org_b])
        db.flush()

        db.add_all(
            [
                OrganizationSettings(organization_id=org_a.id, brand_display_name="Sivalingam Chit Funds"),
                OrganizationSettings(organization_id=org_b.id, brand_display_name="Other Chit Funds"),
            ]
        )

        admin_a = User(
            organization_id=org_a.id,
            role_id=admin_role.id,
            full_name="Admin A",
            email="admin@orga.test",
            password_hash=hash_password("StrongPass123!"),
        )
        agent_a = User(
            organization_id=org_a.id,
            role_id=agent_role.id,
            full_name="Agent A",
            email="agent@orga.test",
            password_hash=hash_password("AgentPass123!"),
        )
        admin_b = User(
            organization_id=org_b.id,
            role_id=admin_role.id,
            full_name="Admin B",
            email="admin@orgb.test",
            password_hash=hash_password("OtherPass123!"),
        )
        db.add_all([admin_a, agent_a, admin_b])
        db.commit()

        ids = {
            "agent_a_id": str(agent_a.id),
            "org_a_id": str(org_a.id),
            "org_b_id": str(org_b.id),
        }

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    yield client, ids
    app.dependency_overrides.pop(get_db, None)
    eng.dispose()


def _login(client: TestClient, email: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_auth_rbac_and_org_isolation(erp_client):
    client, ids = erp_client

    # Unauthorized request blocked
    assert client.get("/api/stores").status_code == 401

    admin_a_tok = _login(client, "admin@orga.test", "StrongPass123!")
    agent_a_tok = _login(client, "agent@orga.test", "AgentPass123!")
    admin_b_tok = _login(client, "admin@orgb.test", "OtherPass123!")

    # Agent cannot create stores
    r = client.post(
        "/api/stores",
        headers=_headers(agent_a_tok),
        json={"store_code": "S1", "name": "Blocked Store", "aliases": ["BS"]},
    )
    assert r.status_code == 403

    # Admin A creates AK Commission
    r = client.post(
        "/api/stores",
        headers=_headers(admin_a_tok),
        json={
            "store_code": "STR-001",
            "name": "AK Commission",
            "aliases": ["AK", "A K", "ஏ கே"],
            "assigned_agent_id": ids["agent_a_id"],
        },
    )
    assert r.status_code == 201, r.text
    store_id = r.json()["store"]["id"]

    # Alias uniqueness enforced within Org A
    dup_alias = client.post(
        "/api/stores",
        headers=_headers(admin_a_tok),
        json={"store_code": "STR-002", "name": "Another", "aliases": ["a k"]},
    )
    assert dup_alias.status_code == 409

    # Org B cannot see Org A's store (tenant isolation)
    org_b_list = client.get("/api/stores", headers=_headers(admin_b_tok)).json()["stores"]
    assert len(org_b_list) == 0
    assert client.get(f"/api/stores/{store_id}", headers=_headers(admin_b_tok)).status_code == 404


def test_chits_manual_voice_batch_rollback_idempotency_and_reversals(erp_client):
    client, ids = erp_client
    admin_tok = _login(client, "admin@orga.test", "StrongPass123!")
    agent_tok = _login(client, "agent@orga.test", "AgentPass123!")

    # Create store assigned to Agent A
    s1 = client.post(
        "/api/stores",
        headers=_headers(admin_tok),
        json={
            "store_code": "STR-001",
            "name": "AK Commission",
            "aliases": ["AK", "ஏ கே"],
            "assigned_agent_id": ids["agent_a_id"],
        },
    ).json()["store"]["id"]
    s2 = client.post(
        "/api/stores",
        headers=_headers(admin_tok),
        json={
            "store_code": "STR-002",
            "name": "Muthu Stores",
            "aliases": ["Muthu", "முத்து"],
            "assigned_agent_id": ids["agent_a_id"],
        },
    ).json()["store"]["id"]

    # Create two chit plans and enroll s1 in BOTH with no default -> must require allocation!
    today = date.today().isoformat()
    p1 = client.post(
        "/api/chits/plans",
        headers=_headers(admin_tok),
        json={
            "name": "Daily 50k",
            "chit_value": 50000,
            "installment_amount": 500,
            "collection_frequency": "daily",
            "duration_count": 100,
            "start_date": today,
        },
    ).json()["plan"]["id"]
    p2 = client.post(
        "/api/chits/plans",
        headers=_headers(admin_tok),
        json={
            "name": "Daily 100k",
            "chit_value": 100000,
            "installment_amount": 1000,
            "collection_frequency": "daily",
            "duration_count": 100,
            "start_date": today,
        },
    ).json()["plan"]["id"]

    m1 = client.post(
        f"/api/chits/plans/{p1}/memberships",
        headers=_headers(admin_tok),
        json={"store_id": s1, "is_default_for_store": False, "schedule_count": 3},
    ).json()["membership"]["id"]
    client.post(
        f"/api/chits/plans/{p2}/memberships",
        headers=_headers(admin_tok),
        json={"store_id": s1, "is_default_for_store": False, "schedule_count": 3},
    )

    # Voice batch without membership_id for s1 MUST fail and rollback atomically (nothing saved)
    fail_batch = client.post(
        "/api/collections/voice/confirm",
        headers=_headers(agent_tok),
        json={
            "idempotency_key": "batch_fail_1",
            "entries": [
                {"store_id": s1, "amount": 500, "client_transaction_id": "tx_fail_1"},
                {"store_id": s2, "amount": 200, "client_transaction_id": "tx_fail_2"},
            ],
        },
    )
    assert fail_batch.status_code == 400
    assert len(client.get("/api/collections", headers=_headers(admin_tok)).json()["collections"]) == 0

    # Now supply membership_id for s1 — should commit BOTH atomically
    ok_batch = client.post(
        "/api/collections/voice/confirm",
        headers=_headers(agent_tok),
        json={
            "idempotency_key": "batch_ok_1",
            "transcript_text": "AK 500 Muthu 200",
            "entries": [
                {"store_id": s1, "membership_id": m1, "amount": 500, "client_transaction_id": "tx_ok_1"},
                {"store_id": s2, "amount": 200, "client_transaction_id": "tx_ok_2"},
            ],
        },
    )
    assert ok_batch.status_code == 201, ok_batch.text
    assert ok_batch.json()["total_amount"] == "700.00"

    # Re-submitting same idempotency_key returns duplicate=True without double posting
    dup_batch = client.post(
        "/api/collections/voice/confirm",
        headers=_headers(agent_tok),
        json={
            "idempotency_key": "batch_ok_1",
            "entries": [
                {"store_id": s1, "membership_id": m1, "amount": 500, "client_transaction_id": "tx_ok_1"},
            ],
        },
    )
    assert dup_batch.status_code == 201
    assert dup_batch.json()["duplicate"] is True

    # Manual collection entry + duplicate client_transaction_id prevention
    man = client.post(
        "/api/collections/manual",
        headers=_headers(agent_tok),
        json={
            "store_id": s2,
            "amount": 300,
            "payment_method": "upi",
            "client_transaction_id": "man_tx_1",
        },
    )
    assert man.status_code == 201
    assert man.json()["duplicate"] is False
    man_id = man.json()["collection"]["id"]

    man_dup = client.post(
        "/api/collections/manual",
        headers=_headers(agent_tok),
        json={
            "store_id": s2,
            "amount": 300,
            "payment_method": "upi",
            "client_transaction_id": "man_tx_1",
        },
    )
    assert man_dup.status_code == 201
    assert man_dup.json()["duplicate"] is True

    # Total confirmed before reversal: 500 + 200 + 300 = 1000.00
    dash = client.get("/api/dashboard", headers=_headers(admin_tok)).json()
    assert dash["kpis"]["todays_total"] == "1000.00"

    # Agent submits correction request (300 -> 450); Admin approves -> reversal + replacement
    corr = client.post(
        "/api/correction-requests",
        headers=_headers(agent_tok),
        json={"collection_id": man_id, "request_type": "correct", "proposed_amount": 450, "reason": "Wrong UPI note"},
    )
    assert corr.status_code == 201
    req_id = corr.json()["request_id"]

    # Agent CANNOT approve their own correction
    assert (
        client.post(
            f"/api/correction-requests/{req_id}/review",
            headers=_headers(agent_tok),
            json={"decision": "approve"},
        ).status_code
        == 403
    )

    rev = client.post(
        f"/api/correction-requests/{req_id}/review",
        headers=_headers(admin_tok),
        json={"decision": "approve"},
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "approved"

    # Confirmed total after replacing 300 with 450: 500 + 200 + 450 = 1150.00
    rep = client.get("/api/reports/collections", headers=_headers(admin_tok)).json()
    assert rep["confirmed_total"] == "1150.00"
    assert rep["reversed_total"] == "300.00"

    # Excel and PDF exports return valid binary streams
    xlsx = client.get("/api/reports/export/excel", headers=_headers(admin_tok))
    assert xlsx.status_code == 200
    assert xlsx.content[:2] == b"PK"

    pdf = client.get("/api/reports/export/pdf", headers=_headers(admin_tok))
    assert pdf.status_code == 200
    assert pdf.content[:4] == b"%PDF"

    # Backdated entry older than default limit (0 days) blocked for agent
    old_date = (date.today() - timedelta(days=5)).isoformat()
    bd = client.post(
        "/api/collections/manual",
        headers=_headers(agent_tok),
        json={
            "store_id": s2,
            "amount": 100,
            "collection_date": old_date,
            "client_transaction_id": "backdate_tx_1",
        },
    )
    assert bd.status_code == 403


def test_learn_alias_from_review_feedback(erp_client):
    client, ids = erp_client
    admin_tok = _login(client, "admin@orga.test", "StrongPass123!")
    agent_tok = _login(client, "agent@orga.test", "AgentPass123!")

    s1 = client.post(
        "/api/stores",
        headers=_headers(admin_tok),
        json={
            "store_code": "STR-001",
            "name": "AK Commission",
            "aliases": ["AK"],
            "assigned_agent_id": ids["agent_a_id"],
        },
    ).json()["store"]["id"]
    s2 = client.post(
        "/api/stores",
        headers=_headers(admin_tok),
        json={
            "store_code": "STR-002",
            "name": "Muthu Stores",
            "aliases": ["Muthu"],
            "assigned_agent_id": ids["agent_a_id"],
        },
    ).json()["store"]["id"]

    # Assigned agent reviews an unknown spoken phrase "A Kay" -> learns permanently for AK Commission
    r1 = client.post(
        f"/api/stores/{s1}/learn-alias",
        headers=_headers(agent_tok),
        json={"alias": "A Kay"},
    )
    assert r1.status_code == 200
    assert r1.json()["learned"] is True

    # Re-learning same phrase for same customer is idempotent
    r2 = client.post(
        f"/api/stores/{s1}/learn-alias",
        headers=_headers(agent_tok),
        json={"alias": "a kay"},
    )
    assert r2.status_code == 200
    assert r2.json()["learned"] is False

    # Trying to bind an already-owned alias to a DIFFERENT customer returns 409
    r3 = client.post(
        f"/api/stores/{s2}/learn-alias",
        headers=_headers(agent_tok),
        json={"alias": "A Kay"},
    )
    assert r3.status_code == 409

    # Verify it appears in GET /api/stores aliases for future voice sessions
    stores = client.get("/api/stores", headers=_headers(agent_tok)).json()["stores"]
    ak = next(s for s in stores if s["id"] == s1)
    assert "A Kay" in ak["aliases"]


def test_auto_generate_customer_code_from_section(erp_client):
    client, _ = erp_client
    admin_tok = _login(client, "admin@orga.test", "StrongPass123!")

    c1 = client.post(
        "/api/stores",
        headers=_headers(admin_tok),
        json={"name": "Alpha Traders", "section": "a"},
    )
    assert c1.status_code == 201
    assert c1.json()["store"]["store_code"] == "A-001"

    c2 = client.post(
        "/api/stores",
        headers=_headers(admin_tok),
        json={"name": "Beta Traders", "section": "A"},
    )
    assert c2.status_code == 201
    assert c2.json()["store"]["store_code"] == "A-002"

    c_ta = client.post(
        "/api/stores",
        headers=_headers(admin_tok),
        json={"name": "அமுதா ஸ்டோர்ஸ்", "section": "அ"},
    )
    assert c_ta.status_code == 201
    assert c_ta.json()["store"]["store_code"] == "அ-001"

    c_none = client.post(
        "/api/stores",
        headers=_headers(admin_tok),
        json={"name": "No Section Store"},
    )
    assert c_none.status_code == 201
    assert c_none.json()["store"]["store_code"] == "CUST-001"
    assert "No Section" in c_none.json()["store"]["aliases"]

    # Auto-generated initialism aliases (e.g. "VK Traders" -> ["VK", "V K"])
    c_vk = client.post(
        "/api/stores",
        headers=_headers(admin_tok),
        json={"name": "VK Traders", "section": "B"},
    )
    assert c_vk.status_code == 201
    assert c_vk.json()["store"]["store_code"] == "B-001"
    assert "VK" in c_vk.json()["store"]["aliases"]
    assert "V K" in c_vk.json()["store"]["aliases"]


def test_monthly_target_non_taken_vs_withdrawn_rule(erp_client):
    client, _ = erp_client
    admin_tok = _login(client, "admin@orga.test", "StrongPass123!")

    store_id = client.post(
        "/api/stores",
        headers=_headers(admin_tok),
        json={"name": "Murugan Silks", "section": "A"},
    ).json()["store"]["id"]

    plan_id = client.post(
        "/api/chits/plans",
        headers=_headers(admin_tok),
        json={
            "name": "Daily 1L Chit",
            "chit_value": 100000,
            "installment_amount": 200,
            "non_prized_monthly_due": 5000,
            "prized_monthly_due": 6000,
            "collection_frequency": "daily",
            "duration_count": 20,
            "start_date": date.today().isoformat(),
        },
    ).json()["plan"]["id"]

    mem_id = client.post(
        f"/api/chits/plans/{plan_id}/memberships",
        headers=_headers(admin_tok),
        json={"store_id": store_id, "schedule_count": 5},
    ).json()["membership"]["id"]

    # Pay ₹200 + ₹300 today -> ₹500 paid toward ₹5,000 non-taken monthly target
    for i, amt in enumerate([200, 300], start=1):
        client.post(
            "/api/collections/manual",
            headers=_headers(admin_tok),
            json={
                "store_id": store_id,
                "membership_id": mem_id,
                "amount": amt,
                "client_transaction_id": f"monthly_tx_{i}",
            },
        )

    mems = client.get("/api/chits/memberships", headers=_headers(admin_tok)).json()["memberships"]
    assert mems[0]["monthly_target"] == "5000.00"
    assert mems[0]["paid_this_month"] == "500.00"
    assert mems[0]["remaining_this_month"] == "4500.00"
    assert mems[0]["month_status"] == "partial"

    # Customer withdraws chit -> target automatically switches from ₹5,000 to ₹6,000!
    upd = client.patch(
        f"/api/chits/memberships/{mem_id}",
        headers=_headers(admin_tok),
        json={"has_withdrawn": True},
    )
    assert upd.status_code == 200
    assert upd.json()["membership"]["monthly_target"] == "6000.00"

    mems_after = client.get("/api/chits/memberships", headers=_headers(admin_tok)).json()["memberships"]
    assert mems_after[0]["monthly_target"] == "6000.00"
    assert mems_after[0]["remaining_this_month"] == "5500.00"

    # Pay remaining ₹5,500 -> month_status becomes fulfilled!
    client.post(
        "/api/collections/manual",
        headers=_headers(admin_tok),
        json={
            "store_id": store_id,
            "membership_id": mem_id,
            "amount": 5500,
            "client_transaction_id": "monthly_tx_3",
        },
    )
    mems_done = client.get("/api/chits/memberships", headers=_headers(admin_tok)).json()["memberships"]
    assert mems_done[0]["remaining_this_month"] == "0.00"
    assert mems_done[0]["month_status"] == "fulfilled"
