"""Lightweight in-memory performance and latency measurement."""

from __future__ import annotations

import time
from collections import deque
from typing import Optional

from app.models import PerformanceMetrics


def now_ms() -> float:
    return time.perf_counter() * 1000.0


class PerformanceTracker:
    """Tracks audio chunk throughput, transcription latency, and parse latency."""

    def __init__(self, window_size: int = 200) -> None:
        self._chunks_received = 0
        self._bytes_received = 0
        self._transcript_events = 0
        self._final_transcript_events = 0
        self._entries_detected = 0
        self._unknowns_detected = 0
        self._first_audio_ms: Optional[float] = None
        self._last_audio_ms: Optional[float] = None

        self._parse_latencies: deque[float] = deque(maxlen=window_size)
        self._transcript_latencies: deque[float] = deque(maxlen=window_size)
        self._detection_latencies: deque[float] = deque(maxlen=window_size)
        self._max_parse_latency = 0.0

    def record_audio_chunk(self, byte_length: int) -> None:
        ts = now_ms()
        self._chunks_received += 1
        self._bytes_received += byte_length
        if self._first_audio_ms is None:
            self._first_audio_ms = ts
        self._last_audio_ms = ts

    def record_transcript_event(self, is_final: bool, received_at_ms: Optional[float] = None) -> Optional[float]:
        self._transcript_events += 1
        if is_final:
            self._final_transcript_events += 1
        ts = received_at_ms if received_at_ms is not None else now_ms()
        latency: Optional[float] = None
        if self._last_audio_ms is not None:
            latency = max(0.0, ts - self._last_audio_ms)
            self._transcript_latencies.append(latency)
        return latency

    def record_parse(self, parse_ms: float, entries_added: int = 0, unknowns_added: int = 0) -> None:
        self._parse_latencies.append(parse_ms)
        if parse_ms > self._max_parse_latency:
            self._max_parse_latency = parse_ms
        self._entries_detected += entries_added
        self._unknowns_detected += unknowns_added

    def record_detection_latency(self, latency_ms: float) -> None:
        self._detection_latencies.append(max(0.0, latency_ms))

    def snapshot(self) -> PerformanceMetrics:
        avg_parse = (
            sum(self._parse_latencies) / len(self._parse_latencies)
            if self._parse_latencies
            else 0.0
        )
        avg_tx = (
            sum(self._transcript_latencies) / len(self._transcript_latencies)
            if self._transcript_latencies
            else None
        )
        last_tx = self._transcript_latencies[-1] if self._transcript_latencies else None
        avg_det = (
            sum(self._detection_latencies) / len(self._detection_latencies)
            if self._detection_latencies
            else None
        )
        return PerformanceMetrics(
            chunks_received=self._chunks_received,
            bytes_received=self._bytes_received,
            transcript_events=self._transcript_events,
            final_transcript_events=self._final_transcript_events,
            avg_parse_latency_ms=round(avg_parse, 3),
            max_parse_latency_ms=round(self._max_parse_latency, 3),
            avg_transcript_latency_ms=round(avg_tx, 2) if avg_tx is not None else None,
            last_transcript_latency_ms=round(last_tx, 2) if last_tx is not None else None,
            avg_detection_latency_ms=round(avg_det, 2) if avg_det is not None else None,
            entries_detected=self._entries_detected,
            unknowns_detected=self._unknowns_detected,
        )

    def reset(self) -> None:
        self.__init__(window_size=self._parse_latencies.maxlen or 200)
