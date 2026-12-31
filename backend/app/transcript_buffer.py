"""Transcript buffer managing partial, revised, and finalized utterance events."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.models import TranscriptEvent


@dataclass
class UtteranceState:
    utterance_idx: int
    text: str = ""
    is_final: bool = False
    revision: int = 0
    last_received_at_ms: float = 0.0


@dataclass(frozen=True)
class BufferUpdate:
    utterance_idx: int
    text: str
    is_final: bool
    is_duplicate: bool
    is_revision: bool
    revision: int
    received_at_ms: float


class TranscriptBuffer:
    """Tracks utterance transcripts incrementally so revisions never cause duplication."""

    def __init__(self) -> None:
        self._utterances: dict[int, UtteranceState] = {}
        self._current_order: list[int] = []

    def ingest(self, event: TranscriptEvent) -> BufferUpdate:
        cleaned = " ".join(event.text.split()).strip()
        state = self._utterances.get(event.utterance_idx)

        if state is None:
            state = UtteranceState(
                utterance_idx=event.utterance_idx,
                text=cleaned,
                is_final=event.is_final,
                revision=1,
                last_received_at_ms=event.received_at_ms,
            )
            self._utterances[event.utterance_idx] = state
            self._current_order.append(event.utterance_idx)
            return BufferUpdate(
                utterance_idx=event.utterance_idx,
                text=cleaned,
                is_final=event.is_final,
                is_duplicate=False,
                is_revision=False,
                revision=1,
                received_at_ms=event.received_at_ms,
            )

        # Ignore duplicate events (exact same text & finalization state)
        if state.text == cleaned and state.is_final == event.is_final:
            return BufferUpdate(
                utterance_idx=event.utterance_idx,
                text=state.text,
                is_final=state.is_final,
                is_duplicate=True,
                is_revision=False,
                revision=state.revision,
                received_at_ms=event.received_at_ms,
            )

        # Ignore stale partial events arriving after an utterance is already finalized
        if state.is_final and not event.is_final:
            return BufferUpdate(
                utterance_idx=event.utterance_idx,
                text=state.text,
                is_final=True,
                is_duplicate=True,
                is_revision=False,
                revision=state.revision,
                received_at_ms=event.received_at_ms,
            )

        is_revision = state.text != cleaned and not cleaned.startswith(state.text)
        state.text = cleaned
        state.is_final = event.is_final
        state.revision += 1
        state.last_received_at_ms = event.received_at_ms

        return BufferUpdate(
            utterance_idx=event.utterance_idx,
            text=state.text,
            is_final=state.is_final,
            is_duplicate=False,
            is_revision=is_revision,
            revision=state.revision,
            received_at_ms=event.received_at_ms,
        )

    def get_utterance(self, utterance_idx: int) -> Optional[UtteranceState]:
        return self._utterances.get(utterance_idx)

    def full_final_text(self) -> str:
        return " ".join(
            self._utterances[idx].text
            for idx in self._current_order
            if self._utterances[idx].is_final and self._utterances[idx].text
        )

    def active_partial_text(self) -> str:
        partials = [
            self._utterances[idx].text
            for idx in self._current_order
            if not self._utterances[idx].is_final and self._utterances[idx].text
        ]
        return partials[-1] if partials else ""

    def clear(self) -> None:
        self._utterances.clear()
        self._current_order.clear()
