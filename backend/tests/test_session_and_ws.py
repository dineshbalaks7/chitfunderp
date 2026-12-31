"""Integration tests for WebSocket reconnection, session persistence, REST API, and Sarvam adapter."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.sarvam_client import build_sarvam_ws_url, parse_sarvam_message


def test_sarvam_url_and_event_parsing():
    cfg = Settings(
        sarvam_api_key="test_key",
        sarvam_ws_url="wss://api.sarvam.ai/speech-to-text-realtime/ws",
        sarvam_model="saaras:v4",
        sarvam_language_code="auto",
        sarvam_stream_type="fast",
        sarvam_mode="transcribe",
        sarvam_sample_rate=16000,
        sarvam_send_keyterms=True,
    )
    url = build_sarvam_ws_url(cfg, ["AK", "Muthu", "ஏ கே"])
    assert url.startswith("wss://api.sarvam.ai/speech-to-text-realtime/ws?")
    assert "model=saaras%3Av4" in url
    assert "language_code=auto" in url
    assert "endpointing=vad" in url
    assert "prefix_padding_ms=" in url
    assert "silence_duration_ms=" in url
    assert "keyterms=" in url

    ev_type, tx, info = parse_sarvam_message('{"event":"session.begin","request_id":"req_1"}', 0)
    assert ev_type == "session.begin"
    assert tx is None
    assert info == "req_1"

    ev_type, tx, _ = parse_sarvam_message(
        '{"event":"transcript.partial","utterance_idx":2,"text":"AK 500"}', 0
    )
    assert ev_type == "transcript.partial"
    assert tx is not None and tx.utterance_idx == 2 and tx.text == "AK 500" and not tx.is_final

    ev_type, tx, _ = parse_sarvam_message(
        '{"event":"transcript.final","utterance_idx":2,"text":"AK 500 Muthu 200"}', 0
    )
    assert ev_type == "transcript.final"
    assert tx is not None and tx.is_final and tx.text == "AK 500 Muthu 200"

    ev_type, tx, info = parse_sarvam_message('{"event":"error","message":"rate limit"}', 0)
    assert ev_type == "error"
    assert tx is None and info == "rate limit"


def test_websocket_connection_interruption_preserves_entries():
    client = TestClient(app)
    sid = "sess_reconnect_test"

    # First connection sends commands
    with client.websocket_connect(f"/ws/voice?session_id={sid}") as ws:
        init_msg = ws.receive_json()
        assert init_msg["type"] == "session_state"
        assert init_msg["session_id"] == sid

        ws.send_json(
            {
                "type": "simulated_transcript",
                "utterance_idx": 0,
                "text": "AK 500 Muthu 200 Arun 400",
                "is_final": True,
            }
        )
        tx_msg = ws.receive_json()
        assert tx_msg["type"] == "transcript"
        col_msg = ws.receive_json()
        assert col_msg["type"] == "collection_update"
        assert col_msg["summary"]["total_amount"] == 1100
        assert col_msg["summary"]["transaction_count"] == 3

    # Reconnect with same session_id — all entries must still be intact in memory
    with client.websocket_connect(f"/ws/voice?session_id={sid}") as ws:
        snap = ws.receive_json()
        assert snap["type"] == "session_state"
        assert snap["summary"]["total_amount"] == 1100
        assert len(snap["entries"]) == 3

    # Edit, confirm, and clear via REST API
    entry_id = snap["entries"][0]["id"]
    patch_res = client.patch(f"/api/sessions/{sid}/entries/{entry_id}", json={"amount": 600})
    assert patch_res.status_code == 200
    assert patch_res.json()["summary"]["total_amount"] == 1200

    confirm_res = client.post(f"/api/sessions/{sid}/confirm")
    assert confirm_res.status_code == 200
    assert confirm_res.json()["summary"]["confirmed"] is True
    assert confirm_res.json()["summary"]["persisted"] is False

    clear_res = client.post(f"/api/sessions/{sid}/clear")
    assert clear_res.status_code == 200
    assert clear_res.json()["summary"]["total_amount"] == 0
    assert clear_res.json()["summary"]["transaction_count"] == 0


def test_sarvam_utterance_offset_prevents_drop_on_resume():
    """When recording is paused and restarted, Sarvam resets utterance_idx to 0.
    With utterance_offset, resumed utterances MUST continue cleanly without being dropped.
    """
    import asyncio
    from app.audio_handler import AudioHandler
    from app.models import TranscriptEvent
    from app.sarvam_client import SarvamStreamingClient
    from app.session_manager import VoiceSession
    from app.store_registry import StoreRegistry
    from pathlib import Path

    registry = StoreRegistry.from_json(Path(__file__).resolve().parent.parent / "data" / "stores.json")
    session = VoiceSession(session_id="resume_test", registry=registry)
    cfg = Settings(sarvam_api_key="test_key")

    received: list[TranscriptEvent] = []

    async def on_tx(ev: TranscriptEvent):
        received.append(ev)
        upd = session.buffer.ingest(ev)
        res = session.parser.process_update(upd)
        session.apply_parse_result(res)

    async def on_status(_s, _m):
        pass

    # Simulate Sarvam stream 1 emitting utterance_idx=0 ("AK 500")
    c1 = SarvamStreamingClient(cfg, AudioHandler(), [], on_tx, on_status, utterance_offset=0)
    asyncio.run(on_tx(TranscriptEvent(utterance_idx=0 + c1._utterance_offset, text="AK 500", is_final=True, received_at_ms=10.0, source="sarvam")))

    # Pause & start Sarvam stream 2 with offset=1; Sarvam emits raw utterance_idx=0 again ("Muthu 200")
    c2 = SarvamStreamingClient(cfg, AudioHandler(), [], on_tx, on_status, utterance_offset=1)
    asyncio.run(on_tx(TranscriptEvent(utterance_idx=0 + c2._utterance_offset, text="Muthu 200", is_final=True, received_at_ms=20.0, source="sarvam")))

    entries = session.list_entries()
    assert [(e.store_id, e.amount) for e in entries] == [(1, 500), (2, 200)]
    assert session.summary().total_amount == 700
