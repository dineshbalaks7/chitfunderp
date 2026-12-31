"""Tests for store registry alias normalization and ambiguity detection."""

from pathlib import Path

from app.models import StoreInfo
from app.store_registry import StoreRegistry, normalize_text

STORES_JSON = Path(__file__).resolve().parent.parent / "data" / "stores.json"


def test_load_sample_stores():
    registry = StoreRegistry.from_json(STORES_JSON)
    assert len(registry.list_stores()) == 6
    assert "AK" in registry.keyterms()


def test_alias_normalization_english_and_tamil():
    registry = StoreRegistry.from_json(STORES_JSON)

    cases = [
        ("AK", 1),
        ("A K", 1),
        ("a.k.", 1),
        ("ஏ கே", 1),
        ("ஏகே", 1),
        ("Muthu", 2),
        ("முத்து", 2),
        ("Arun", 3),
        ("அருண்", 3),
        ("Raja", 4),
        ("ராஜா", 4),
        ("Kumar", 5),
        ("குமார்", 5),
        ("SK", 6),
        ("S K", 6),
        ("எஸ் கே", 6),
    ]

    for phrase, expected_id in cases:
        tokens = normalize_text(phrase).split(" ")
        match = registry.match_at(tokens, 0)
        assert match is not None, f"Failed to match alias: {phrase}"
        assert match.store.id == expected_id
        assert match.confidence == "exact"


def test_ambiguous_alias_detection():
    registry = StoreRegistry(
        [
            StoreInfo(id=1, name="Raja North", aliases=["Raja"]),
            StoreInfo(id=2, name="Raja South", aliases=["Raja"]),
        ]
    )
    match = registry.match_at(["raja"], 0)
    assert match is not None
    assert match.confidence == "ambiguous"
