"""Tests for the deterministic incremental transaction parser and transcript buffer."""

from pathlib import Path

from app.models import StoreInfo, TranscriptEvent
from app.session_manager import VoiceSession
from app.store_registry import StoreRegistry

STORES_JSON = Path(__file__).resolve().parent.parent / "data" / "stores.json"


def _make_session() -> VoiceSession:
    registry = StoreRegistry.from_json(STORES_JSON)
    return VoiceSession(session_id="test_sess", registry=registry)


def _feed(session: VoiceSession, text: str, utt_idx: int = 0, is_final: bool = True):
    event = TranscriptEvent(
        utterance_idx=utt_idx,
        text=text,
        is_final=is_final,
        received_at_ms=100.0,
        source="simulated",
    )
    upd = session.buffer.ingest(event)
    res = session.parser.process_update(upd)
    session.apply_parse_result(res)
    return res


def test_single_store_and_amount():
    s = _make_session()
    _feed(s, "AK 500", utt_idx=0, is_final=True)
    entries = s.list_entries()
    assert len(entries) == 1
    assert entries[0].store_name == "AK Commission"
    assert entries[0].amount == 500
    assert entries[0].status == "finalized"
    assert s.summary().total_amount == 500


def test_multiple_stores_continuous_speech_no_punctuation():
    s = _make_session()
    _feed(s, "AK 500 Muthu 200 Arun 400 Raja 1000 Kumar 750", utt_idx=0, is_final=True)
    entries = s.list_entries()
    assert [(e.store_id, e.amount) for e in entries] == [
        (1, 500),
        (2, 200),
        (3, 400),
        (4, 1000),
        (5, 750),
    ]
    assert s.summary().total_amount == 2850


def test_english_and_tamil_word_commands():
    s = _make_session()
    _feed(s, "AK five hundred", utt_idx=0, is_final=True)
    _feed(s, "ஏ கே ஐநூறு", utt_idx=1, is_final=True)
    _feed(s, "முத்து இருநூறு", utt_idx=2, is_final=True)
    _feed(s, "Arun four hundred", utt_idx=3, is_final=True)
    entries = s.list_entries()
    assert [(e.store_id, e.amount) for e in entries] == [
        (1, 500),
        (1, 500),
        (2, 200),
        (3, 400),
    ]
    assert s.summary().total_amount == 1600


def test_incomplete_partial_amount_not_finalized_prematurely():
    s = _make_session()
    res1 = _feed(s, "AK five", utt_idx=0, is_final=False)
    assert len(s.list_entries()) == 0
    assert "five" in res1.pending_text.lower()

    res2 = _feed(s, "AK five hundred", utt_idx=0, is_final=False)
    # Still partial & word-based, held until next store or finalization
    assert len(s.list_entries()) == 0
    assert "five hundred" in res2.pending_text.lower()

    _feed(s, "AK five hundred Muthu 200", utt_idx=0, is_final=False)
    entries = s.list_entries()
    assert len(entries) == 2
    assert entries[0].store_id == 1 and entries[0].amount == 500 and entries[0].status == "finalized"
    assert entries[1].store_id == 2 and entries[1].amount == 200 and entries[1].status == "provisional"

    _feed(s, "AK five hundred Muthu 200", utt_idx=0, is_final=True)
    entries = s.list_entries()
    assert len(entries) == 2
    assert all(e.status == "finalized" for e in entries)
    assert s.summary().total_amount == 700


def test_revised_and_repeated_transcript_events_no_duplicates():
    s = _make_session()
    _feed(s, "AK 500", utt_idx=0, is_final=False)
    assert len(s.list_entries()) == 1
    first_id = s.list_entries()[0].id

    # Exact duplicate event
    _feed(s, "AK 500", utt_idx=0, is_final=False)
    assert len(s.list_entries()) == 1

    # Revision changes amount 500 -> 550
    _feed(s, "AK 550", utt_idx=0, is_final=False)
    entries = s.list_entries()
    assert len(entries) == 1
    assert entries[0].id == first_id
    assert entries[0].amount == 550

    # Finalize same utterance
    _feed(s, "AK 550", utt_idx=0, is_final=True)
    assert len(s.list_entries()) == 1
    assert s.list_entries()[0].status == "finalized"

    # Stale partial arriving AFTER finalization must be ignored
    _feed(s, "AK 500", utt_idx=0, is_final=False)
    assert s.list_entries()[0].amount == 550


def test_legitimate_repeated_collections_preserved():
    s = _make_session()
    _feed(s, "AK 500 AK 500", utt_idx=0, is_final=True)
    _feed(s, "AK 500", utt_idx=1, is_final=True)
    entries = s.list_entries()
    assert len(entries) == 3
    assert all(e.store_id == 1 and e.amount == 500 for e in entries)
    assert s.summary().total_amount == 1500


def test_unknown_store_flagged_and_parsing_continues():
    s = _make_session()
    _feed(s, "AK 500 Ganesh 300 Muthu 200", utt_idx=0, is_final=True)
    entries = s.list_entries()
    unknowns = s.list_unknowns()
    assert [(e.store_id, e.amount) for e in entries] == [(1, 500), (2, 200)]
    assert len(unknowns) == 1
    assert unknowns[0].spoken_name == "Ganesh"
    assert unknowns[0].amount == 300
    assert s.summary().total_amount == 700


def test_ambiguous_store_flagged_for_review():
    registry = StoreRegistry(
        [
            StoreInfo(id=1, name="Raja Stores", aliases=["Raja"], section="A"),
            StoreInfo(id=2, name="Raja Stores", aliases=["Raja"], section="B"),
            StoreInfo(id=3, name="Muthu Stores", aliases=["Muthu"], section="A"),
        ]
    )
    s = VoiceSession(session_id="ambig_sess", registry=registry)
    # Without group spoken -> must ask to confirm which group (A vs B)
    _feed(s, "Raja 500 Muthu 200", utt_idx=0, is_final=True)
    assert len(s.list_entries()) == 1
    assert s.list_entries()[0].store_id == 3
    assert len(s.list_unknowns()) == 1
    unk = s.list_unknowns()[0]
    assert "multiple groups" in unk.reason.lower()
    assert {(c.store_id, c.section) for c in unk.candidates} == {(1, "A"), (2, "B")}

    # With group spoken ("Raja 500 B") -> auto-resolves straight to Group B!
    _feed(s, "Raja 500 B", utt_idx=1, is_final=True)
    entries = s.list_entries()
    assert len(entries) == 2
    assert entries[1].store_id == 2
    assert entries[1].section == "B"
    assert entries[1].amount == 500


def test_invalid_or_missing_amount_flagged():
    s = _make_session()
    _feed(s, "AK Muthu 200", utt_idx=0, is_final=True)
    assert len(s.list_entries()) == 1
    assert s.list_entries()[0].store_id == 2
    assert len(s.list_unknowns()) == 1
    assert "missing" in s.list_unknowns()[0].reason.lower()

    _feed(s, "Arun zero", utt_idx=1, is_final=True)
    assert len(s.list_unknowns()) == 2


def test_trailing_section_codes_english_and_tamil():
    s = _make_session()
    _feed(s, "AK 500 D Muthu 200 B Arun 400 அ", utt_idx=0, is_final=True)
    entries = s.list_entries()
    assert [(e.store_id, e.amount, e.section) for e in entries] == [
        (1, 500, "D"),
        (2, 200, "B"),
        (3, 400, "அ"),
    ]
    assert entries[0].raw_text == "AK 500 D"
    assert s.summary().total_amount == 1100

    # Ensure a following store alias like "SK" is NOT swallowed as a section code
    _feed(s, "AK 500 SK 300", utt_idx=1, is_final=True)
    entries2 = s.list_entries()
    assert [(e.store_id, e.amount, e.section) for e in entries2[3:]] == [
        (1, 500, None),
        (6, 300, None),
    ]


def test_glued_tokens_spoken_section_tanglish_and_fuzzy_recovery():
    s = _make_session()
    # Glued tokens + spoken letter name "dee" + Tanglish numbers + minor spelling slips
    _feed(s, "AK500D Mutthu irunooru Arunn 400 dee Raja aayiram", utt_idx=0, is_final=True)
    entries = s.list_entries()
    assert [(e.store_id, e.amount, e.section) for e in entries] == [
        (1, 500, "D"),
        (2, 200, None),
        (3, 400, "D"),
        (4, 1000, None),
    ]
    assert entries[1].confidence == "fuzzy"
    assert entries[2].confidence == "fuzzy"
    assert s.summary().total_amount == 2100


def test_unknown_spoken_name_suggests_closest_matches():
    s = _make_session()
    _feed(s, "muthukumar 200", utt_idx=0, is_final=True)
    unknowns = s.list_unknowns()
    assert len(unknowns) == 1
    suggested_ids = [c.store_id for c in unknowns[0].candidates]
    # Both Muthu Stores (2) and Kumar Stores (5) must be suggested as closest matches
    assert 2 in suggested_ids
    assert 5 in suggested_ids
