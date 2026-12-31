"""Sarvam AI Realtime Streaming STT WebSocket client (saaras:v4).

Verified against Sarvam AI docs (docs.sarvam.ai):
- Endpoint: wss://api.sarvam.ai/speech-to-text-realtime/ws
- Auth header: Api-Subscription-Key: <key>
- Query params: model, language_code, stream_type, mode, sample_rate, optional keyterms
- Audio frame JSON: {"event": "audio_input", "audio": "<base64-pcm16>"}
- Server events: session.begin, transcript.partial, transcript.final, error
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Awaitable, Callable, Optional
from urllib.parse import urlencode

import websockets
from websockets.asyncio.client import ClientConnection

from app.audio_handler import AudioHandler
from app.config import Settings
from app.models import TranscriptEvent
from app.performance import now_ms

logger = logging.getLogger(__name__)

TranscriptCallback = Callable[[TranscriptEvent], Awaitable[None]]
StatusCallback = Callable[[str, Optional[str]], Awaitable[None]]


def build_sarvam_ws_url(settings: Settings, keyterms: Optional[list[str]] = None) -> str:
    """Build the Sarvam AI Realtime Streaming WebSocket URL with accuracy-tuned parameters."""
    params: dict[str, str] = {
        "model": settings.sarvam_model,
        "language_code": settings.sarvam_language_code,
        "stream_type": settings.sarvam_stream_type,
        "mode": settings.sarvam_mode,
        "sample_rate": str(settings.sarvam_sample_rate),
        "endpointing": settings.sarvam_endpointing,
    }
    if settings.sarvam_endpointing.lower() == "vad":
        params["threshold"] = str(settings.sarvam_vad_threshold)
        params["silence_duration_ms"] = str(settings.sarvam_silence_duration_ms)
        params["prefix_padding_ms"] = str(settings.sarvam_prefix_padding_ms)
        params["min_speech_duration_ms"] = str(settings.sarvam_min_speech_duration_ms)

    if settings.sarvam_send_keyterms and keyterms:
        deduped: list[str] = []
        seen: set[str] = set()
        for raw in keyterms:
            t = raw.strip()
            if not t or len(t) > 64:
                continue
            key = t.casefold()
            if key in seen:
                continue
            seen.add(key)
            deduped.append(t)
            if len(deduped) >= 50:
                break
        if deduped:
            params["keyterms"] = json.dumps(deduped, ensure_ascii=False)
    return f"{settings.sarvam_ws_url}?{urlencode(params)}"


def parse_sarvam_message(raw_message: str | bytes, fallback_utterance_idx: int) -> tuple[str, Optional[TranscriptEvent], Optional[str]]:
    """Parse a JSON message from Sarvam AI Realtime STT.

    Returns (event_type, transcript_event_or_none, error_or_info_message).
    """
    if isinstance(raw_message, bytes):
        raw_message = raw_message.decode("utf-8", errors="replace")

    try:
        data = json.loads(raw_message)
    except json.JSONDecodeError:
        return "invalid", None, f"Invalid JSON from Sarvam: {raw_message[:120]}"

    event_type = str(data.get("event") or data.get("type") or "").strip().lower()

    if event_type == "session.begin":
        return event_type, None, str(data.get("request_id") or "")

    if event_type in {"transcript.partial", "partial"}:
        text = str(data.get("text") or data.get("transcript") or "").strip()
        utt_idx = int(data.get("utterance_idx", fallback_utterance_idx))
        if not text:
            return event_type, None, None
        return (
            event_type,
            TranscriptEvent(
                utterance_idx=utt_idx,
                text=text,
                is_final=False,
                received_at_ms=now_ms(),
                source="sarvam",
            ),
            None,
        )

    if event_type in {"transcript.final", "final"}:
        text = str(data.get("text") or data.get("transcript") or "").strip()
        utt_idx = int(data.get("utterance_idx", fallback_utterance_idx))
        if not text:
            return event_type, None, None
        return (
            event_type,
            TranscriptEvent(
                utterance_idx=utt_idx,
                text=text,
                is_final=True,
                received_at_ms=now_ms(),
                source="sarvam",
            ),
            None,
        )

    if event_type == "error":
        err = data.get("message") or data.get("error") or str(data)
        return event_type, None, str(err)

    return event_type or "unknown", None, None


class SarvamStreamingClient:
    """Maintains ONE persistent WebSocket connection to Sarvam AI per active voice session."""

    def __init__(
        self,
        settings: Settings,
        audio_handler: AudioHandler,
        keyterms: list[str],
        on_transcript: TranscriptCallback,
        on_status: StatusCallback,
        utterance_offset: int = 0,
    ) -> None:
        self._settings = settings
        self._audio_handler = audio_handler
        self._keyterms = keyterms
        self._on_transcript = on_transcript
        self._on_status = on_status

        self._ws: Optional[ClientConnection] = None
        self._recv_task: Optional[asyncio.Task[None]] = None
        self._closed = False
        self._connected = False
        self._utterance_offset = utterance_offset
        self._utterance_counter = 0
        self._request_id: Optional[str] = None
        self._send_lock = asyncio.Lock()

    @property
    def is_connected(self) -> bool:
        return self._connected and self._ws is not None and not self._closed

    @property
    def request_id(self) -> Optional[str]:
        return self._request_id

    async def connect(self) -> None:
        if not self._settings.has_sarvam_key:
            raise RuntimeError(
                "SARVAM_API_KEY is not configured on the backend. Add it to backend/.env."
            )

        self._closed = False
        url = build_sarvam_ws_url(self._settings, self._keyterms)
        headers = {"Api-Subscription-Key": self._settings.sarvam_api_key}

        await self._on_status("connecting", "Connecting to Sarvam AI Streaming STT...")
        try:
            self._ws = await websockets.connect(
                url,
                additional_headers=headers,
                ping_interval=20,
                ping_timeout=20,
                max_size=4 * 1024 * 1024,
            )
            self._connected = True
            self._recv_task = asyncio.create_task(self._receive_loop())
            await self._on_status("connected", "Connected to Sarvam AI (saaras:v4)")
        except Exception as exc:
            self._connected = False
            logger.exception("Failed to connect to Sarvam AI WebSocket")
            await self._on_status("error", f"Sarvam connection failed: {exc}")
            raise

    async def send_audio(self, pcm_bytes: bytes) -> None:
        if not self.is_connected or self._ws is None:
            return
        payload = json.dumps(self._audio_handler.to_sarvam_audio_event(pcm_bytes))
        async with self._send_lock:
            if self._ws is not None and not self._closed:
                await self._ws.send(payload)

    async def flush(self) -> None:
        if not self.is_connected or self._ws is None:
            return
        async with self._send_lock:
            if self._ws is not None and not self._closed:
                await self._ws.send(json.dumps({"event": "flush"}))

    async def close(self) -> None:
        self._closed = True
        self._connected = False
        ws = self._ws
        self._ws = None
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                pass
        if self._recv_task is not None:
            self._recv_task.cancel()
            try:
                await self._recv_task
            except asyncio.CancelledError:
                pass
            self._recv_task = None

    async def _receive_loop(self) -> None:
        ws = self._ws
        if ws is None:
            return
        try:
            async for raw_message in ws:
                event_type, tx_event, info = parse_sarvam_message(
                    raw_message, self._utterance_counter
                )
                if event_type == "session.begin":
                    self._request_id = info
                    await self._on_status("ready", f"Sarvam session started ({info})" if info else "Sarvam session started")
                elif event_type == "error":
                    await self._on_status("error", f"Sarvam error: {info}")
                elif tx_event is not None:
                    raw_idx = tx_event.utterance_idx
                    # Offset utterance_idx so resumed Sarvam streams never collide with finalized utterances
                    tx_event.utterance_idx = raw_idx + self._utterance_offset
                    await self._on_transcript(tx_event)
                    if tx_event.is_final:
                        self._utterance_counter = max(self._utterance_counter, raw_idx + 1)
        except asyncio.CancelledError:
            raise
        except websockets.ConnectionClosed as exc:
            self._connected = False
            if not self._closed:
                reason_part = f" — {exc.reason}" if exc.reason else ""
                await self._on_status(
                    "disconnected",
                    f"Sarvam connection interrupted (code {exc.code}{reason_part}). Entries preserved in memory.",
                )
        except Exception as exc:
            self._connected = False
            logger.exception("Error in Sarvam receive loop")
            if not self._closed:
                await self._on_status("error", f"Sarvam stream error: {exc}")
