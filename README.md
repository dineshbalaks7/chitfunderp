# Sivalingam Chit Funds ERP — Phase 2

Full daily collection Chit Fund ERP extending the Phase 1 continuous AI Voice Collection Engine with **PostgreSQL (Neon)**, **SQLAlchemy 2.x**, **Alembic migrations**, **RBAC authentication**, **atomic financial ledger**, **store & chit plan management**, **dashboard**, and **Excel/PDF reports**.

---

## Key Features Implemented

- **Database (Neon PostgreSQL 18):** 17 normalized tables with UUID PKs, `organization_id` tenant isolation, foreign keys, unique constraints, indexes, and `NUMERIC(14, 2)` monetary columns (`Decimal` only — zero floating-point math).
- **Authentication & RBAC:** `bcrypt` password hashing, `PyJWT` expiring bearer tokens, backend-enforced `admin` / `agent` roles and organization isolation.
- **Store & Alias Management:** DB-backed stores with unique store codes, Tamil/English aliases (uniqueness enforced per organization), agent assignment, and ledger-derived balances.
- **Chit Plans & Memberships:** Daily/weekly/monthly plans, multiple memberships per store, automatic installment schedule & expected-installment ledger generation, and mandatory allocation selection when multiple memberships exist without a default.
- **Collections & Financial Ledger:**
  - Manual collection entry (`cash` / `upi` / `bank`) with `client_transaction_id` idempotency.
  - Continuous AI Voice Collection reusing Phase 1 Sarvam AI (`saaras:v4`) streaming, WebSocket, buffer, parser, and number normalization, loading authorized DB aliases once per session (`/ws/voice/erp`).
  - Atomic voice batch confirmation (`POST /api/collections/voice/confirm`) with full validation and rollback on any error.
  - Immutable ledger: confirmed transactions are never deleted/overwritten; corrections use linked reversal + replacement entries requiring Administrator approval.
- **Reports & Exports:** Daily/monthly/store/collector collection reports, pending installments, chit summaries, plus **OpenPyXL Excel (`.xlsx`)** and **ReportLab PDF (`.pdf`)** exports matching DB totals.
- **Audit & Privacy:** Audit logging for login, store, membership, collection, reversal, approval, and settings changes. Raw audio is **not** retained by default; transcript retention days are configurable per organization.

---

## Windows Setup Instructions

### 1. Backend
```powershell
cd "e:\chitfund ERP\backend"
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Apply database migrations to Neon PostgreSQL
alembic upgrade head

# Optional: seed DEV-ONLY sample stores, plan, and users (prints random dev passwords once)
python scripts/seed_dev.py

# Start FastAPI server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 2. Frontend
```powershell
cd "e:\chitfund ERP\frontend"
npm install
npm run dev
```
Open `http://localhost:5173`.

### 3. Run Automated Tests
```powershell
cd "e:\chitfund ERP\backend"
.\.venv\Scripts\pytest -v
```

---

## Documented Business Rules & Assumptions (Owner Approval Needed)
- Auction, dividend, penalty, and payout formulas are **intentionally not implemented** in Phase 2 pending owner-approved rules.
- Default `allow_agent_backdated_days` is `0` (same-day only for agents; admins may adjust in Settings).
- Default `transcript_retention_days` is `30` and `retain_raw_audio` is `false`.
- Weekly installments advance by 7 days; monthly installments advance by 30 days.
