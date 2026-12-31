"""Audio format validation, PCM16 framing, and base64 encoding for Sarvam streaming."""

from __future__ import annotations

import base64
import math
import struct
from dataclasses import dataclass


@dataclass(frozen=True)
class AudioChunkInfo:
    byte_length: int
    sample_count: int
    duration_ms: float
    rms: float
    is_valid: bool


class AudioHandler:
    """Validates and packages raw 16-bit little-endian mono PCM chunks."""

    def __init__(self, sample_rate: int = 16000, channels: int = 1, sample_width: int = 2) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self.sample_width = sample_width
        self._frame_size = channels * sample_width

    def inspect(self, pcm_bytes: bytes) -> AudioChunkInfo:
        byte_len = len(pcm_bytes)
        if byte_len == 0 or (byte_len % self._frame_size) != 0:
            return AudioChunkInfo(
                byte_length=byte_len,
                sample_count=0,
                duration_ms=0.0,
                rms=0.0,
                is_valid=False,
            )

        sample_count = byte_len // self.sample_width
        duration_ms = (sample_count / (self.sample_rate * self.channels)) * 1000.0
        rms = self.compute_rms(pcm_bytes)
        return AudioChunkInfo(
            byte_length=byte_len,
            sample_count=sample_count,
            duration_ms=duration_ms,
            rms=rms,
            is_valid=True,
        )

    def compute_rms(self, pcm_bytes: bytes) -> float:
        sample_count = len(pcm_bytes) // 2
        if sample_count == 0:
            return 0.0
        samples = struct.unpack(f"<{sample_count}h", pcm_bytes[: sample_count * 2])
        sum_sq = sum(s * s for s in samples)
        return math.sqrt(sum_sq / sample_count) / 32768.0

    def encode_base64(self, pcm_bytes: bytes) -> str:
        return base64.b64encode(pcm_bytes).decode("ascii")

    def to_sarvam_audio_event(self, pcm_bytes: bytes) -> dict[str, str]:
        """Format payload for Sarvam Realtime STT: wss://api.sarvam.ai/speech-to-text-realtime/ws."""
        return {
            "event": "audio_input",
            "audio": self.encode_base64(pcm_bytes),
        }
