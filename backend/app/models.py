"""Shared Pydantic data models for the voice collection engine."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class StoreInfo(BaseModel):
    id: int
    name: str
    aliases: list[str] = Field(default_factory=list)
    section: Optional[str] = None
    store_code: Optional[str] = None


TransactionStatus = Literal["provisional", "finalized", "edited"]
UnknownStatus = Literal["needs_review", "resolved", "dismissed"]


class CollectionEntry(BaseModel):
    id: str
    store_id: int
    store_name: str
    matched_alias: str
    amount: int = Field(gt=0)
    section: Optional[str] = None
    raw_text: str
    utterance_idx: int
    token_start: int
    token_end: int
    status: TransactionStatus = "finalized"
    confidence: str = "exact"
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    detection_latency_ms: Optional[float] = None


class UnknownCandidate(BaseModel):
    store_id: int
    store_name: str
    section: Optional[str] = None
    store_code: Optional[str] = None


class UnknownEntry(BaseModel):
    id: str
    spoken_name: str
    amount: Optional[int] = None
    section: Optional[str] = None
    raw_text: str
    reason: str
    utterance_idx: int
    token_start: int
    token_end: int
    candidates: list[UnknownCandidate] = Field(default_factory=list)
    status: UnknownStatus = "needs_review"
    created_at: str = Field(default_factory=utc_now_iso)


class TranscriptEvent(BaseModel):
    utterance_idx: int
    text: str
    is_final: bool
    received_at_ms: float
    source: Literal["sarvam", "simulated"] = "sarvam"


class PerformanceMetrics(BaseModel):
    chunks_received: int = 0
    bytes_received: int = 0
    transcript_events: int = 0
    final_transcript_events: int = 0
    avg_parse_latency_ms: float = 0.0
    max_parse_latency_ms: float = 0.0
    avg_transcript_latency_ms: Optional[float] = None
    last_transcript_latency_ms: Optional[float] = None
    avg_detection_latency_ms: Optional[float] = None
    entries_detected: int = 0
    unknowns_detected: int = 0


class SessionSummary(BaseModel):
    session_id: str
    confirmed: bool = False
    confirmed_at: Optional[str] = None
    total_amount: int = 0
    transaction_count: int = 0
    provisional_count: int = 0
    unknown_count: int = 0
    persisted: bool = False
    note: str = "In-memory session storage only. Confirmed sessions are not yet permanently saved."


class UpdateEntryRequest(BaseModel):
    store_id: Optional[int] = None
    amount: Optional[int] = Field(default=None, gt=0)


class ResolveUnknownRequest(BaseModel):
    store_id: int
    amount: int = Field(gt=0)
