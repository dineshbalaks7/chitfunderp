"""Authentication, user management, and organization settings endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.database import get_db
from app.db_models import AuditLog, Organization, OrganizationSettings, Role, User
from app.security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["auth"])


class LoginRequest(BaseModel):
    email: str
    password: str
    organization_code: Optional[str] = None


class CreateUserRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=4, max_length=160)
    phone: Optional[str] = None
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(default="agent")  # admin | agent


class UpdateSettingsRequest(BaseModel):
    brand_display_name: Optional[str] = None
    allow_agent_backdated_days: Optional[int] = Field(default=None, ge=0, le=30)
    transcript_retention_days: Optional[int] = Field(default=None, ge=1, le=365)
    retain_raw_audio: Optional[bool] = None
    require_membership_allocation: Optional[bool] = None


def _serialize_user(user: User) -> dict:
    return {
        "id": str(user.id),
        "organization_id": str(user.organization_id),
        "organization_name": user.organization.name,
        "organization_code": user.organization.code,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role.name,
        "is_active": user.is_active,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


@router.post("/auth/login")
def login(body: LoginRequest, db: Session = Depends(get_db)) -> dict:
    email = body.email.strip().lower()
    stmt = select(User).where(User.email == email, User.is_active.is_(True))
    if body.organization_code:
        org = db.scalar(
            select(Organization).where(Organization.code == body.organization_code.strip().upper())
        )
        if org is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials.")
        stmt = stmt.where(User.organization_id == org.id)

    matches = db.scalars(stmt).all()
    if not matches:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials.")

    user = None
    for candidate in matches:
        if verify_password(body.password, candidate.password_hash):
            user = candidate
            break
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials.")

    user.last_login_at = datetime.now(timezone.utc)
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="user.login",
        entity_type="user",
        entity_id=str(user.id),
        details={"email": user.email, "role": user.role.name},
    )
    db.commit()

    token, expires_in = create_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": _serialize_user(user),
    }


@router.get("/auth/me")
def me(current_user: User = Depends(get_current_user)) -> dict:
    return {"user": _serialize_user(current_user)}


@router.get("/users")
def list_users(
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    users = db.scalars(
        select(User)
        .where(User.organization_id == current_user.organization_id)
        .order_by(User.full_name.asc())
    ).all()
    return {"users": [_serialize_user(u) for u in users]}


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    body: CreateUserRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    role_name = body.role.strip().lower()
    if role_name not in {"admin", "agent"}:
        raise HTTPException(status_code=400, detail="Role must be 'admin' or 'agent'.")
    role = db.scalar(select(Role).where(Role.name == role_name))
    if role is None:
        raise HTTPException(status_code=500, detail="Role configuration missing.")

    email = body.email.strip().lower()
    exists = db.scalar(
        select(User).where(
            User.organization_id == current_user.organization_id,
            User.email == email,
        )
    )
    if exists is not None:
        raise HTTPException(status_code=409, detail="A user with this email already exists.")

    user = User(
        organization_id=current_user.organization_id,
        role_id=role.id,
        full_name=body.full_name.strip(),
        email=email,
        phone=body.phone.strip() if body.phone else None,
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.flush()
    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="user.created",
        entity_type="user",
        entity_id=str(user.id),
        details={"email": user.email, "role": role_name},
    )
    db.commit()
    db.refresh(user)
    return {"user": _serialize_user(user)}


@router.patch("/users/{user_id}/status")
def toggle_user_status(
    user_id: uuid.UUID,
    is_active: bool,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    user = db.scalar(
        select(User).where(
            User.id == user_id,
            User.organization_id == current_user.organization_id,
        )
    )
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    user.is_active = is_active
    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="user.status_updated",
        entity_type="user",
        entity_id=str(user.id),
        details={"is_active": is_active},
    )
    db.commit()
    return {"user": _serialize_user(user)}


@router.get("/settings")
def get_org_settings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    cfg = db.scalar(
        select(OrganizationSettings).where(
            OrganizationSettings.organization_id == current_user.organization_id
        )
    )
    if cfg is None:
        cfg = OrganizationSettings(
            organization_id=current_user.organization_id,
            brand_display_name=current_user.organization.name,
        )
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return {
        "brand_display_name": cfg.brand_display_name,
        "currency_code": cfg.currency_code,
        "allow_agent_backdated_days": cfg.allow_agent_backdated_days,
        "transcript_retention_days": cfg.transcript_retention_days,
        "retain_raw_audio": cfg.retain_raw_audio,
        "require_membership_allocation": cfg.require_membership_allocation,
    }


@router.patch("/settings")
def update_org_settings(
    body: UpdateSettingsRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    cfg = db.scalar(
        select(OrganizationSettings).where(
            OrganizationSettings.organization_id == current_user.organization_id
        )
    )
    if cfg is None:
        cfg = OrganizationSettings(
            organization_id=current_user.organization_id,
            brand_display_name=current_user.organization.name,
        )
        db.add(cfg)
        db.flush()

    changes: dict = {}
    for field_name in (
        "brand_display_name",
        "allow_agent_backdated_days",
        "transcript_retention_days",
        "retain_raw_audio",
        "require_membership_allocation",
    ):
        val = getattr(body, field_name)
        if val is not None:
            setattr(cfg, field_name, val)
            changes[field_name] = val

    record_audit(
        db,
        organization_id=current_user.organization_id,
        actor_user_id=current_user.id,
        action="settings.updated",
        entity_type="organization_settings",
        entity_id=str(cfg.id),
        details=changes,
    )
    db.commit()
    return {
        "brand_display_name": cfg.brand_display_name,
        "currency_code": cfg.currency_code,
        "allow_agent_backdated_days": cfg.allow_agent_backdated_days,
        "transcript_retention_days": cfg.transcript_retention_days,
        "retain_raw_audio": cfg.retain_raw_audio,
        "require_membership_allocation": cfg.require_membership_allocation,
    }


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = 50,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.organization_id == current_user.organization_id)
        .order_by(AuditLog.created_at.desc())
        .limit(min(max(limit, 1), 200))
    ).all()
    return {
        "logs": [
            {
                "id": str(r.id),
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "actor_user_id": str(r.actor_user_id) if r.actor_user_id else None,
                "details": r.details,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }
