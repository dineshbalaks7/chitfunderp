"""Bridge between PostgreSQL authorized stores and Phase 1 in-memory StoreRegistry."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db_models import ChitMembership, Store, StoreAssignment, User
from app.models import StoreInfo
from app.store_registry import StoreRegistry


@dataclass
class AuthorizedVoiceRegistry:
    registry: StoreRegistry
    int_to_store_uuid: dict[int, uuid.UUID] = field(default_factory=dict)
    store_memberships: dict[str, list[dict]] = field(default_factory=dict)
    stores_payload: list[dict] = field(default_factory=list)
    extra_keyterms: list[str] = field(default_factory=list)


def load_voice_registry_for_user(db: Session, user: User) -> AuthorizedVoiceRegistry:
    """Load active, authorized stores and aliases once into memory for a voice session.

    - Admin: all active stores in their organization.
    - Agent: only active stores assigned to them in their organization.
    """
    stmt = (
        select(Store)
        .options(selectinload(Store.aliases))
        .where(
            Store.organization_id == user.organization_id,
            Store.is_active.is_(True),
        )
        .order_by(Store.name.asc())
    )
    if user.role.name != "admin":
        assigned_subq = select(StoreAssignment.store_id).where(
            StoreAssignment.organization_id == user.organization_id,
            StoreAssignment.agent_id == user.id,
            StoreAssignment.is_active.is_(True),
        )
        stmt = stmt.where(Store.id.in_(assigned_subq))

    stores = db.scalars(stmt).all()
    store_ids = [s.id for s in stores]

    memberships_by_store: dict[uuid.UUID, list[dict]] = {}
    if store_ids:
        mem_rows = db.scalars(
            select(ChitMembership)
            .where(
                ChitMembership.organization_id == user.organization_id,
                ChitMembership.store_id.in_(store_ids),
                ChitMembership.status == "active",
            )
            .order_by(ChitMembership.is_default_for_store.desc(), ChitMembership.created_at.asc())
        ).all()
        for m in mem_rows:
            memberships_by_store.setdefault(m.store_id, []).append(
                {
                    "id": str(m.id),
                    "plan_id": str(m.chit_plan_id),
                    "plan_name": m.chit_plan.name,
                    "member_label": m.member_label,
                    "installment_amount": str(m.chit_plan.installment_amount),
                    "is_default": m.is_default_for_store,
                }
            )

    infos: list[StoreInfo] = []
    int_to_uuid: dict[int, uuid.UUID] = {}
    store_memberships_str: dict[str, list[dict]] = {}
    stores_payload: list[dict] = []

    for idx, store in enumerate(stores, start=1):
        alias_list = [a.alias for a in store.aliases]
        infos.append(
            StoreInfo(
                id=idx,
                name=store.name,
                aliases=alias_list,
                section=store.section,
                store_code=store.store_code,
            )
        )
        int_to_uuid[idx] = store.id
        m_list = memberships_by_store.get(store.id, [])
        store_memberships_str[str(store.id)] = m_list
        stores_payload.append(
            {
                "id": idx,
                "store_uuid": str(store.id),
                "store_code": store.store_code,
                "section": store.section,
                "name": store.name,
                "aliases": alias_list,
                "memberships": m_list,
                "requires_allocation": len(m_list) > 1 and not any(m["is_default"] for m in m_list),
            }
        )

    sections_seen: list[str] = []
    for s in stores:
        if s.section and s.section.strip() and s.section.strip() not in sections_seen:
            sections_seen.append(s.section.strip())

    return AuthorizedVoiceRegistry(
        registry=StoreRegistry(infos),
        int_to_store_uuid=int_to_uuid,
        store_memberships=store_memberships_str,
        stores_payload=stores_payload,
        extra_keyterms=sections_seen,
    )
