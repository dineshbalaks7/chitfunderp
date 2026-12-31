"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

# Load .env from backend/ first, then project root as fallback
load_dotenv(BACKEND_DIR / ".env", override=False)
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _normalize_database_url(raw: str) -> str:
    url = raw.strip().strip('"').strip("'")
    if url.startswith("DATABASE_URL="):
        url = url.split("=", 1)[1].strip().strip('"').strip("'")
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


@dataclass(frozen=True)
class Settings:
    # Database (Neon PostgreSQL)
    database_url: str = field(
        default_factory=lambda: _normalize_database_url(os.getenv("DATABASE_URL", ""))
    )
    test_database_url: str = field(default_factory=lambda: os.getenv("TEST_DATABASE_URL", "").strip())

    # Authentication / JWT
    jwt_secret_key: str = field(
        default_factory=lambda: os.getenv("JWT_SECRET_KEY", "").strip()
    )
    jwt_algorithm: str = field(default_factory=lambda: os.getenv("JWT_ALGORITHM", "HS256").strip())
    jwt_access_token_minutes: int = field(
        default_factory=lambda: int(os.getenv("JWT_ACCESS_TOKEN_MINUTES", "480"))
    )

    # Sarvam AI Realtime Streaming STT
    sarvam_api_key: str = field(
        default_factory=lambda: os.getenv("SARVAM_API_KEY", "").strip().strip('"').strip("'")
    )
    sarvam_ws_url: str = field(
        default_factory=lambda: os.getenv(
            "SARVAM_WS_URL", "wss://api.sarvam.ai/speech-to-text-realtime/ws"
        ).strip()
    )
    sarvam_model: str = field(default_factory=lambda: os.getenv("SARVAM_MODEL", "saaras:v4").strip())
    sarvam_language_code: str = field(
        default_factory=lambda: os.getenv("SARVAM_LANGUAGE_CODE", "auto").strip()
    )
    sarvam_stream_type: str = field(
        default_factory=lambda: os.getenv("SARVAM_STREAM_TYPE", "balanced").strip()
    )
    sarvam_mode: str = field(
        default_factory=lambda: os.getenv("SARVAM_MODE", "codemix").strip()
    )
    sarvam_sample_rate: int = field(
        default_factory=lambda: int(os.getenv("SARVAM_SAMPLE_RATE", "16000"))
    )
    sarvam_send_keyterms: bool = field(
        default_factory=lambda: _bool_env("SARVAM_SEND_KEYTERMS", True)
    )
    sarvam_endpointing: str = field(
        default_factory=lambda: os.getenv("SARVAM_ENDPOINTING", "vad").strip()
    )
    sarvam_vad_threshold: float = field(
        default_factory=lambda: float(os.getenv("SARVAM_VAD_THRESHOLD", "0.35"))
    )
    sarvam_silence_duration_ms: int = field(
        default_factory=lambda: int(os.getenv("SARVAM_SILENCE_DURATION_MS", "750"))
    )
    sarvam_prefix_padding_ms: int = field(
        default_factory=lambda: int(os.getenv("SARVAM_PREFIX_PADDING_MS", "400"))
    )
    sarvam_min_speech_duration_ms: int = field(
        default_factory=lambda: int(os.getenv("SARVAM_MIN_SPEECH_DURATION_MS", "180"))
    )

    # Server
    backend_host: str = field(default_factory=lambda: os.getenv("BACKEND_HOST", "0.0.0.0"))
    backend_port: int = field(default_factory=lambda: int(os.getenv("BACKEND_PORT", "8000")))
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if origin.strip()
        )
    )
    stores_file: Path = field(
        default_factory=lambda: _resolve_stores_path(os.getenv("STORES_FILE", "data/stores.json"))
    )

    @property
    def has_sarvam_key(self) -> bool:
        return bool(
            self.sarvam_api_key
            and self.sarvam_api_key != "your_sarvam_api_subscription_key_here"
        )

    @property
    def has_database_url(self) -> bool:
        return bool(self.database_url)


def _resolve_stores_path(raw: str) -> Path:
    path = Path(raw)
    if path.is_absolute():
        return path
    return (BACKEND_DIR / path).resolve()


settings = Settings()
