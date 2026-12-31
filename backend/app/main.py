"""FastAPI entrypoint for Sivalingam Chit Funds ERP (Phase 2).

Integrates the Phase 1 continuous AI Voice Collection Engine with PostgreSQL (Neon),
RBAC authentication, store & chit management, atomic financial ledger, and reports.
"""

from __future__ import annotations

import logging
import uuid
from typing import Optional

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from app.audio_handler import AudioHandler
from app.config import settings
from app.database import SessionLocal
from app.db_models import User
from app.models import ResolveUnknownRequest, UpdateEntryRequest
from app.routers import auth, chits, collections, dashboard, reports, stores
from app.security import decode_access_token
from app.session_manager import SessionManager
from app.store_registry import StoreRegistry
from app.voice_db import load_voice_registry_for_user
from app.ws_manager import VoiceWebSocketHandler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

# Phase 1 sample registry kept strictly for legacy /ws/voice fallback & Phase 1 tests
store_registry = StoreRegistry.from_json(settings.stores_file)
session_manager = SessionManager(store_registry)
erp_session_manager = SessionManager(store_registry)
audio_handler = AudioHandler(sample_rate=settings.sarvam_sample_rate)

app = FastAPI(
    title="Sivalingam Chit Funds — ERP & AI Voice Collection Engine",
    version="2.0.0-phase2",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Phase 2 ERP routers
app.include_router(auth.router)
app.include_router(stores.router)
app.include_router(chits.router)
app.include_router(collections.router)
app.include_router(dashboard.router)
app.include_router(reports.router)


@app.get("/api/health")
async def health() -> dict:
    return {
        "status": "ok",
        "service": "sivalingam-chitfund-erp",
        "phase": 2,
        "database_configured": settings.has_database_url,
        "sarvam_configured": settings.has_sarvam_key,
        "sarvam_model": settings.sarvam_model,
        "sarvam_ws_url": settings.sarvam_ws_url,
        "active_voice_sessions": session_manager.count() + erp_session_manager.count(),
    }


# ---------------------------------------------------------------------------
# Phase 1 backward-compatible in-memory voice endpoints (kept for existing tests)
# ---------------------------------------------------------------------------

@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str) -> dict:
    session = session_manager.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return {
        "session_id": session.session_id,
        "entries": [e.model_dump() for e in session.list_entries()],
        "unknowns": [u.model_dump() for u in session.list_unknowns()],
        "summary": session.summary().model_dump(),
        "metrics": session.metrics_snapshot().model_dump(),
        "final_transcript": session.buffer.full_final_text(),
        "partial_transcript": session.buffer.active_partial_text(),
    }


@app.patch("/api/sessions/{session_id}/entries/{entry_id}")
async def update_entry(session_id: str, entry_id: str, body: UpdateEntryRequest) -> dict:
    session = session_manager.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    try:
        updated = session.update_entry(entry_id, store_id=body.store_id, amount=body.amount)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    return {
        "entry": updated.model_dump(),
        "summary": session.summary().model_dump(),
    }


@app.delete("/api/sessions/{session_id}/entries/{entry_id}")
async def delete_entry(session_id: str, entry_id: str) -> dict:
    session = session_manager.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if not session.delete_entry(entry_id):
        raise HTTPException(status_code=404, detail="Entry not found")
    return {
        "deleted_id": entry_id,
        "summary": session.summary().model_dump(),
    }


@app.post("/api/sessions/{session_id}/unknowns/{unknown_id}/resolve")
async def resolve_unknown(
    session_id: str, unknown_id: str, body: ResolveUnknownRequest
) -> dict:
    session = session_manager.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    try:
        entry = session.resolve_unknown(unknown_id, store_id=body.store_id, amount=body.amount)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if entry is None:
        raise HTTPException(status_code=404, detail="Unknown entry not found")
    return {
        "entry": entry.model_dump(),
        "resolved_unknown_id": unknown_id,
        "summary": session.summary().model_dump(),
    }


@app.delete("/api/sessions/{session_id}/unknowns/{unknown_id}")
async def dismiss_unknown(session_id: str, unknown_id: str) -> dict:
    session = session_manager.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if not session.dismiss_unknown(unknown_id):
        raise HTTPException(status_code=404, detail="Unknown entry not found")
    return {
        "dismissed_id": unknown_id,
        "summary": session.summary().model_dump(),
    }


@app.post("/api/sessions/{session_id}/clear")
async def clear_session(session_id: str) -> dict:
    session = session_manager.get_or_create(session_id)
    session.clear()
    return {
        "cleared": True,
        "summary": session.summary().model_dump(),
        "metrics": session.metrics_snapshot().model_dump(),
    }


@app.post("/api/sessions/{session_id}/confirm")
async def confirm_session(session_id: str) -> dict:
    session = session_manager.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    summary = session.confirm()
    return {
        "summary": summary.model_dump(),
        "entries": [e.model_dump() for e in session.list_entries()],
        "unknowns": [u.model_dump() for u in session.list_unknowns()],
    }


@app.websocket("/ws/voice")
async def voice_websocket(
    websocket: WebSocket,
    session_id: Optional[str] = Query(default=None),
) -> None:
    handler = VoiceWebSocketHandler(
        websocket=websocket,
        settings=settings,
        registry=store_registry,
        session_manager=session_manager,
        audio_handler=audio_handler,
    )
    await handler.run(session_id=session_id)


# ---------------------------------------------------------------------------
# Phase 2 Authenticated DB-backed continuous voice WebSocket
# ---------------------------------------------------------------------------

@app.websocket("/ws/voice/erp")
async def erp_voice_websocket(
    websocket: WebSocket,
    token: str = Query(...),
    session_id: Optional[str] = Query(default=None),
) -> None:
    if SessionLocal is None:
        await websocket.close(code=1011, reason="Database not configured")
        return

    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload["sub"])
        org_id = uuid.UUID(payload["org_id"])
    except Exception:
        await websocket.close(code=4401, reason="Invalid or expired token")
        return

    with SessionLocal() as db:
        user = db.scalar(
            select(User).where(
                User.id == user_id,
                User.organization_id == org_id,
                User.is_active.is_(True),
            )
        )
        if user is None:
            await websocket.close(code=4401, reason="User inactive or not found")
            return
        auth_registry = load_voice_registry_for_user(db, user)

    scoped_manager = SessionManager(auth_registry.registry)
    handler = VoiceWebSocketHandler(
        websocket=websocket,
        settings=settings,
        registry=auth_registry.registry,
        session_manager=scoped_manager,
        audio_handler=audio_handler,
        extra_keyterms=auth_registry.extra_keyterms,
    )
    # Send enriched DB store metadata right after initial connection
    original_send = handler._send_session_snapshot

    async def _enriched_snapshot(session):
        await original_send(session)
        await handler.send_json(
            {
                "type": "erp_stores_meta",
                "stores": auth_registry.stores_payload,
            }
        )

    handler._send_session_snapshot = _enriched_snapshot  # type: ignore[method-assign]
    await handler.run(session_id=session_id)


# ---------------------------------------------------------------------------
# Serve built React SPA from frontend/dist when deployed as a single service
# ---------------------------------------------------------------------------
_FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    _assets_dir = _FRONTEND_DIST / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith(("api/", "ws/")):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = _FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(_FRONTEND_DIST / "index.html"))
