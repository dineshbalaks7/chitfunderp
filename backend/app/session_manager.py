"""In-memory session manager preserving entries across recoverable reconnects."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Optional

from app.models import (
    CollectionEntry,
    PerformanceMetrics,
    SessionSummary,
    UnknownEntry,
    utc_now_iso,
)
from app.performance import PerformanceTracker
from app.store_registry import StoreRegistry
from app.transaction_parser import IncrementalTransactionParser, ParseResult
from app.transcript_buffer import TranscriptBuffer


@dataclass
class VoiceSession:
    session_id: str
    registry: StoreRegistry
    buffer: TranscriptBuffer = field(default_factory=TranscriptBuffer)
    parser: IncrementalTransactionParser = field(init=False)
    metrics: PerformanceTracker = field(default_factory=PerformanceTracker)
    entries: dict[str, CollectionEntry] = field(default_factory=dict)
    entry_order: list[str] = field(default_factory=list)
    unknowns: dict[str, UnknownEntry] = field(default_factory=dict)
    unknown_order: list[str] = field(default_factory=list)
    confirmed: bool = False
    confirmed_at: Optional[str] = None
    created_at: str = field(default_factory=utc_now_iso)
    # Tracks user-deleted or user-edited IDs so subsequent revisions won't resurrect/overwrite them
    deleted_entry_ids: set[str] = field(default_factory=set)
    edited_entry_ids: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.parser = IncrementalTransactionParser(self.registry)

    def apply_parse_result(self, result: ParseResult) -> tuple[list[CollectionEntry], list[str], list[UnknownEntry], list[str]]:
        changed_entries: list[CollectionEntry] = []
        removed_entries: list[str] = []
        changed_unknowns: list[UnknownEntry] = []
        removed_unknowns: list[str] = []

        for entry in result.upserted_entries:
            if entry.id in self.deleted_entry_ids:
                continue
            if entry.id in self.edited_entry_ids:
                # Preserve user's manual edit
                continue
            if entry.id not in self.entries:
                self.entry_order.append(entry.id)
            self.entries[entry.id] = entry
            changed_entries.append(entry)

        for rem_id in result.removed_entry_ids:
            if rem_id in self.entries and rem_id not in self.edited_entry_ids:
                self.entries.pop(rem_id, None)
                if rem_id in self.entry_order:
                    self.entry_order.remove(rem_id)
                removed_entries.append(rem_id)

        for unk in result.upserted_unknowns:
            if unk.id not in self.unknowns:
                self.unknown_order.append(unk.id)
            self.unknowns[unk.id] = unk
            changed_unknowns.append(unk)

        for rem_id in result.removed_unknown_ids:
            if rem_id in self.unknowns:
                self.unknowns.pop(rem_id, None)
                if rem_id in self.unknown_order:
                    self.unknown_order.remove(rem_id)
                removed_unknowns.append(rem_id)

        return changed_entries, removed_entries, changed_unknowns, removed_unknowns

    def list_entries(self) -> list[CollectionEntry]:
        return [self.entries[eid] for eid in self.entry_order if eid in self.entries]

    def list_unknowns(self) -> list[UnknownEntry]:
        return [
            self.unknowns[uid]
            for uid in self.unknown_order
            if uid in self.unknowns and self.unknowns[uid].status == "needs_review"
        ]

    def update_entry(
        self,
        entry_id: str,
        store_id: Optional[int] = None,
        amount: Optional[int] = None,
    ) -> Optional[CollectionEntry]:
        entry = self.entries.get(entry_id)
        if entry is None:
            return None
        if store_id is not None:
            store = self.registry.get_store(store_id)
            if store is None:
                raise ValueError(f"Unknown store_id: {store_id}")
            entry.store_id = store.id
            entry.store_name = store.name
        if amount is not None:
            if amount <= 0:
                raise ValueError("Amount must be greater than zero")
            entry.amount = amount
        entry.status = "edited"
        entry.updated_at = utc_now_iso()
        self.edited_entry_ids.add(entry_id)
        return entry

    def delete_entry(self, entry_id: str) -> bool:
        if entry_id not in self.entries:
            return False
        self.entries.pop(entry_id, None)
        if entry_id in self.entry_order:
            self.entry_order.remove(entry_id)
        self.deleted_entry_ids.add(entry_id)
        return True

    def resolve_unknown(self, unknown_id: str, store_id: int, amount: int) -> Optional[CollectionEntry]:
        unk = self.unknowns.get(unknown_id)
        if unk is None:
            return None
        store = self.registry.get_store(store_id)
        if store is None:
            raise ValueError(f"Unknown store_id: {store_id}")
        if amount <= 0:
            raise ValueError("Amount must be greater than zero")

        unk.status = "resolved"
        entry = CollectionEntry(
            id=f"tx_{uuid.uuid4().hex[:10]}",
            store_id=store.id,
            store_name=store.name,
            matched_alias=unk.spoken_name,
            amount=amount,
            raw_text=unk.raw_text,
            utterance_idx=unk.utterance_idx,
            token_start=unk.token_start,
            token_end=unk.token_end,
            status="edited",
            confidence="manual",
        )
        self.entries[entry.id] = entry
        self.entry_order.append(entry.id)
        self.edited_entry_ids.add(entry.id)
        return entry

    def dismiss_unknown(self, unknown_id: str) -> bool:
        unk = self.unknowns.get(unknown_id)
        if unk is None:
            return False
        unk.status = "dismissed"
        return True

    def summary(self) -> SessionSummary:
        entries = self.list_entries()
        unknowns = self.list_unknowns()
        total = sum(e.amount for e in entries)
        provisional = sum(1 for e in entries if e.status == "provisional")
        return SessionSummary(
            session_id=self.session_id,
            confirmed=self.confirmed,
            confirmed_at=self.confirmed_at,
            total_amount=total,
            transaction_count=len(entries),
            provisional_count=provisional,
            unknown_count=len(unknowns),
            persisted=False,
        )

    def confirm(self) -> SessionSummary:
        # Promote any remaining provisional entries to finalized upon explicit confirmation
        for entry in self.entries.values():
            if entry.status == "provisional":
                entry.status = "finalized"
                entry.updated_at = utc_now_iso()
        self.confirmed = True
        self.confirmed_at = utc_now_iso()
        return self.summary()

    def clear(self) -> None:
        self.buffer.clear()
        self.parser.reset()
        self.metrics.reset()
        self.entries.clear()
        self.entry_order.clear()
        self.unknowns.clear()
        self.unknown_order.clear()
        self.deleted_entry_ids.clear()
        self.edited_entry_ids.clear()
        self.confirmed = False
        self.confirmed_at = None

    def metrics_snapshot(self) -> PerformanceMetrics:
        return self.metrics.snapshot()


class SessionManager:
    """In-memory session store ready to be backed by SQLite/PostgreSQL in a later phase."""

    def __init__(self, registry: StoreRegistry) -> None:
        self._registry = registry
        self._sessions: dict[str, VoiceSession] = {}

    def get_or_create(self, session_id: Optional[str] = None) -> VoiceSession:
        sid = (session_id or "").strip() or f"sess_{uuid.uuid4().hex[:12]}"
        session = self._sessions.get(sid)
        if session is None:
            session = VoiceSession(session_id=sid, registry=self._registry)
            self._sessions[sid] = session
        return session

    def get(self, session_id: str) -> Optional[VoiceSession]:
        return self._sessions.get(session_id)

    def count(self) -> int:
        return len(self._sessions)
