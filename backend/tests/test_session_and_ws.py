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
