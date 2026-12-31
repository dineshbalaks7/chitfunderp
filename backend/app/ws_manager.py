"""WebSocket connection manager coordinating client sockets, Sarvam streaming, and parser."""

from __future__ import annotations

import json
import logging
from typing import Optional

from fastapi import WebSocket, WebSocketDisconnect

from app.audio_handler import AudioHandler
from app.config import Settings
from app.models import TranscriptEvent
from app.performance import now_ms
from app.sarvam_client import SarvamStreamingClient
from app.session_manager import SessionManager, VoiceSession
from app.store_registry import StoreRegistry

logger = logging.getLogger(__name__)


class VoiceWebSocketHandler:
    """Handles a single frontend WebSocket session while preserving data across reconnects."""

    def __init__(
        self,
        websocket: WebSocket,
        settings: Settings,
        registry: StoreRegistry,
        session_manager: SessionManager,
        audio_handler: AudioHandler,
        extra_keyterms: Optional[list[str]] = None,
    ) -> None:
        self._ws = websocket
        self._settings = settings
        self._registry = registry
        self._sessions = session_manager
        self._audio = audio_handler
        self._extra_keyterms = extra_keyterms or []
        self._session: Optional[VoiceSession] = None
        self._sarvam: Optional[SarvamStreamingClient] = None
        self._recording = False
        self._next_utterance_idx = 0

    async def send_json(self, payload: dict) -> None:
        try:
            await self._ws.send_json(payload)
        except Exception:
            pass

    async def _send_session_snapshot(self, session: VoiceSession) -> None:
        await self.send_json(
            {
                "type": "session_state",
                "session_id": session.session_id,
                "sarvam_configured": self._settings.has_sarvam_key,
                "sarvam_model": self._settings.sarvam_model,
                "stores": [s.model_dump() for s in self._registry.list_stores()],
                "entries": [e.model_dump() for e in session.list_entries()],
                "unknowns": [u.model_dump() for u in session.list_unknowns()],
                "summary": session.summary().model_dump(),
                "metrics": session.metrics_snapshot().model_dump(),
                "final_transcript": session.buffer.full_final_text(),
                "partial_transcript": session.buffer.active_partial_text(),
            }
        )

    async def handle_transcript_event(self, event: TranscriptEvent) -> None:
        session = self._session
        if session is None:
            return

        # Keep monotonic high-water mark so resume/reconnect always gets fresh utterance_idx values
        if event.utterance_idx >= self._next_utterance_idx:
            self._next_utterance_idx = event.utterance_idx + 1

        tx_latency_ms = session.metrics.record_transcript_event(
            is_final=event.is_final, received_at_ms=event.received_at_ms
        )

        parse_start = now_ms()
        buf_update = session.buffer.ingest(event)
        parse_result = session.parser.process_update(
            buf_update, detection_latency_ms=tx_latency_ms
        )
        parse_ms = now_ms() - parse_start

        changed_entries, removed_entries, changed_unknowns, removed_unknowns = (
            session.apply_parse_result(parse_result)
        )

        session.metrics.record_parse(
            parse_ms=parse_ms,
            entries_added=len(changed_entries),
            unknowns_added=len(changed_unknowns),
        )
        if tx_latency_ms is not None and changed_entries:
            session.metrics.record_detection_latency(tx_latency_ms + parse_ms)

        # Always emit transcript update so the UI shows live transcription immediately
        await self.send_json(
            {
                "type": "transcript",
                "utterance_idx": event.utterance_idx,
                "text": buf_update.text,
                "is_final": buf_update.is_final,
                "is_duplicate": buf_update.is_duplicate,
                "pending_text": parse_result.pending_text,
                "full_final_text": session.buffer.full_final_text(),
                "partial_text": session.buffer.active_partial_text(),
                "source": event.source,
                "parse_latency_ms": round(parse_ms, 3),
                "transcript_latency_ms": round(tx_latency_ms, 2)
                if tx_latency_ms is not None
                else None,
            }
        )

        # Emit incremental collection updates if anything changed
        if changed_entries or removed_entries or changed_unknowns or removed_unknowns:
            await self.send_json(
                {
                    "type": "collection_update",
                    "upserted_entries": [e.model_dump() for e in changed_entries],
                    "removed_entry_ids": removed_entries,
                    "upserted_unknowns": [u.model_dump() for u in changed_unknowns],
                    "removed_unknown_ids": removed_unknowns,
                    "summary": session.summary().model_dump(),
                    "metrics": session.metrics_snapshot().model_dump(),
                }
            )

    async def _on_sarvam_status(self, status: str, message: Optional[str]) -> None:
        await self.send_json(
            {
                "type": "sarvam_status",
                "status": status,
                "message": message or "",
            }
        )

    async def _start_recording(self) -> None:
        # If recording flag is stale because Sarvam dropped, allow clean reconnect
        if self._recording and (self._sarvam is not None and self._sarvam.is_connected):
            return
        if not self._settings.has_sarvam_key:
            self._recording = True
            await self._on_sarvam_status(
                "unconfigured",
                "SARVAM_API_KEY is not set on backend. Live STT disabled; use Simulate or add key in backend/.env.",
            )
            await self.send_json({"type": "recording_state", "recording": True, "mode": "simulated"})
            return

        if self._sarvam is None or not self._sarvam.is_connected:
            combined_keyterms = [*self._registry.keyterms(), *self._extra_keyterms]
            self._sarvam = SarvamStreamingClient(
                settings=self._settings,
                audio_handler=self._audio,
                keyterms=combined_keyterms,
                on_transcript=self.handle_transcript_event,
                on_status=self._on_sarvam_status,
                utterance_offset=self._next_utterance_idx,
            )
            try:
                await self._sarvam.connect()
            except Exception as exc:
                self._recording = False
                await self.send_json(
                    {
                        "type": "error",
                        "message": f"Could not start Sarvam streaming: {exc}",
                    }
                )
                return

        self._recording = True
        await self.send_json({"type": "recording_state", "recording": True, "mode": "sarvam"})

    async def _stop_recording(self) -> None:
        if not self._recording:
            return
        self._recording = False
        if self._sarvam is not None:
            try:
                await self._sarvam.flush()
            except Exception:
                pass
            await self._sarvam.close()
            self._sarvam = None
        await self.send_json({"type": "recording_state", "recording": False})

    async def run(self, session_id: Optional[str]) -> None:
        await self._ws.accept()
        session = self._sessions.get_or_create(session_id)
        self._session = session

        await self._send_session_snapshot(session)

        try:
            while True:
                message = await self._ws.receive()
                if message.get("type") == "websocket.disconnect":
                    break

                # Binary frame: raw 16kHz mono PCM16 audio chunk
                if message.get("bytes") is not None:
                    pcm_bytes: bytes = message["bytes"]
                    info = self._audio.inspect(pcm_bytes)
                    if not info.is_valid:
                        continue
                    session.metrics.record_audio_chunk(info.byte_length)
                    if self._sarvam is not None and self._sarvam.is_connected:
                        await self._sarvam.send_audio(pcm_bytes)
                    continue

                # Text frame: JSON control command or simulated transcript event
                raw_text = message.get("text")
                if not raw_text:
                    continue
                try:
                    data = json.loads(raw_text)
                except json.JSONDecodeError:
                    await self.send_json({"type": "error", "message": "Invalid JSON command"})
                    continue

                action = str(data.get("type") or "").strip().lower()
                if action == "start":
                    await self._start_recording()
                elif action == "stop":
                    await self._stop_recording()
                elif action == "ping":
                    await self.send_json(
                        {
                            "type": "pong",
                            "metrics": session.metrics_snapshot().model_dump(),
                        }
                    )
                elif action == "simulated_transcript":
                    # Allows deterministic testing & demo without calling Sarvam AI
                    text = str(data.get("text") or "").strip()
                    utt_idx = int(data.get("utterance_idx", 0))
                    is_final = bool(data.get("is_final", False))
                    await self.handle_transcript_event(
                        TranscriptEvent(
                            utterance_idx=utt_idx,
                            text=text,
                            is_final=is_final,
                            received_at_ms=now_ms(),
                            source="simulated",
                        )
                    )
                elif action == "learn_alias":
                    store_id = int(data.get("store_id", 0))
                    alias = str(data.get("alias") or "").strip()
                    added = self._registry.add_alias(store_id, alias) if store_id and alias else False
                    await self.send_json(
                        {
                            "type": "alias_learned",
                            "store_id": store_id,
                            "alias": alias,
                            "added": added,
                        }
                    )
                elif action == "sync":
                    await self._send_session_snapshot(session)
                else:
                    await self.send_json(
                        {"type": "error", "message": f"Unknown command type: {action}"}
                    )

        except WebSocketDisconnect:
            logger.info("Client disconnected from session %s (entries preserved)", session.session_id)
        except Exception:
            logger.exception("Unexpected error in WS session %s", session.session_id)
        finally:
            if self._sarvam is not None:
                await self._sarvam.close()
                self._sarvam = None
