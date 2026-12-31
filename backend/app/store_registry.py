"""In-memory store registry with deterministic alias normalization and matching."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

from app.models import StoreInfo

_PUNCT_RE = re.compile(r"[.,;:!?\"'()\[\]{}\-_/\\|₹]+")
_SPACE_RE = re.compile(r"\s+")


def normalize_text(value: str) -> str:
    """Normalize English and Tamil text for deterministic dictionary matching."""
    text = unicodedata.normalize("NFC", value)
    text = _PUNCT_RE.sub(" ", text)
    text = text.casefold()
    text = _SPACE_RE.sub(" ", text).strip()
    return text


def compact_key(value: str) -> str:
    """Remove all spaces for compact alias matching (e.g. 'a k' -> 'ak', 'ஏ கே' -> 'ஏகே')."""
    return normalize_text(value).replace(" ", "")


def _is_edit_distance_at_most_one(a: str, b: str) -> bool:
    """Fast O(n) check for Levenshtein distance <= 1 (handles single ASR typo/doubled letter)."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diffs = 0
        for ca, cb in zip(a, b):
            if ca != cb:
                diffs += 1
                if diffs > 1:
                    return False
        return True
    # Ensure a is shorter
    if la > lb:
        a, b = b, a
        la, lb = lb, la
    ia = ib = 0
    skipped = False
    while ia < la and ib < lb:
        if a[ia] == b[ib]:
            ia += 1
            ib += 1
        elif not skipped:
            skipped = True
            ib += 1
        else:
            return False
    return True


@dataclass(frozen=True)
class AliasMatch:
    store: StoreInfo
    matched_alias: str
    token_start: int
    token_end: int  # exclusive
    confidence: str = "exact"
    candidates: tuple[StoreInfo, ...] = ()


class StoreRegistry:
    """Loads store aliases once into memory for O(1) / prefix lookup."""

    def __init__(self, stores: list[StoreInfo]) -> None:
        self._stores_by_id: dict[int, StoreInfo] = {}
        self._alias_map: dict[str, list[StoreInfo]] = {}
        self._compact_map: dict[str, list[StoreInfo]] = {}
        self._max_alias_tokens: int = 1
        self._keyterms: list[str] = []

        self._load(stores)

    def _load(self, stores: list[StoreInfo]) -> None:
        seen_keyterms: set[str] = set()
        for store in stores:
            self._stores_by_id[store.id] = store
            candidates = [store.name, *store.aliases]
            for raw_alias in candidates:
                norm = normalize_text(raw_alias)
                if not norm:
                    continue
                self._alias_map.setdefault(norm, [])
                if all(s.id != store.id for s in self._alias_map[norm]):
                    self._alias_map[norm].append(store)

                comp = norm.replace(" ", "")
                if comp:
                    self._compact_map.setdefault(comp, [])
                    if all(s.id != store.id for s in self._compact_map[comp]):
                        self._compact_map[comp].append(store)

                token_count = len(norm.split(" "))
                if token_count > self._max_alias_tokens:
                    self._max_alias_tokens = token_count

                # Add clean short aliases to Sarvam keyterms (limit 50 terms, 64 chars)
                kt = raw_alias.strip()
                if kt and len(kt) <= 64 and kt.casefold() not in seen_keyterms:
                    seen_keyterms.add(kt.casefold())
                    self._keyterms.append(kt)

    @classmethod
    def from_json(cls, path: Path) -> "StoreRegistry":
        if not path.exists():
            raise FileNotFoundError(f"Store registry JSON not found: {path}")
        with path.open("r", encoding="utf-8") as f:
            payload = json.load(f)
        raw_stores = payload.get("stores", payload if isinstance(payload, list) else [])
        stores = [StoreInfo.model_validate(item) for item in raw_stores]
        return cls(stores)

    def list_stores(self) -> list[StoreInfo]:
        return list(self._stores_by_id.values())

    def get_store(self, store_id: int) -> Optional[StoreInfo]:
        return self._stores_by_id.get(store_id)

    def add_alias(self, store_id: int, raw_alias: str) -> bool:
        """Dynamically teach the in-memory registry a new spoken alias for the current session."""
        store = self._stores_by_id.get(store_id)
        if store is None:
            return False
        clean = raw_alias.strip()
        norm = normalize_text(clean)
        if not norm:
            return False

        # Never silently hijack an alias already mapped to a different store
        existing = self._alias_map.get(norm)
        if existing and any(s.id != store_id for s in existing):
            return False

        self._alias_map.setdefault(norm, [])
        if all(s.id != store_id for s in self._alias_map[norm]):
            self._alias_map[norm].append(store)

        comp = norm.replace(" ", "")
        if comp:
            self._compact_map.setdefault(comp, [])
            if all(s.id != store_id for s in self._compact_map[comp]):
                self._compact_map[comp].append(store)

        tok_count = len(norm.split(" "))
        if tok_count > self._max_alias_tokens:
            self._max_alias_tokens = tok_count

        if clean not in store.aliases:
            store.aliases.append(clean)
        if len(clean) <= 64 and clean.casefold() not in {k.casefold() for k in self._keyterms}:
            self._keyterms.append(clean)
        return True

    def keyterms(self, limit: int = 50) -> list[str]:
        return self._keyterms[:limit]

    @property
    def max_alias_tokens(self) -> int:
        return self._max_alias_tokens

    def match_at(self, normalized_tokens: list[str], start: int) -> Optional[AliasMatch]:
        """Try longest-match alias starting at token index `start`.

        Returns None if no alias matches. If an alias is ambiguous (maps to multiple
        stores), returns confidence='ambiguous' with the first store candidate.
        """
        remaining = len(normalized_tokens) - start
        if remaining <= 0:
            return None

        upper = min(self._max_alias_tokens, remaining)
        for length in range(upper, 0, -1):
            phrase = " ".join(normalized_tokens[start : start + length])
            matches = self._alias_map.get(phrase)
            if matches:
                confidence = "exact" if len(matches) == 1 else "ambiguous"
                return AliasMatch(
                    store=matches[0],
                    matched_alias=phrase,
                    token_start=start,
                    token_end=start + length,
                    confidence=confidence,
                    candidates=tuple(matches),
                )

        # Fallback: compact match (e.g., joined single letters "a"+"k" -> "ak", or "ஏ"+"கே" -> "ஏகே")
        for length in range(min(3, remaining), 0, -1):
            comp = "".join(normalized_tokens[start : start + length])
            matches = self._compact_map.get(comp)
            if matches and (length == 1 or len(comp) >= 2):
                confidence = "exact" if len(matches) == 1 else "ambiguous"
                return AliasMatch(
                    store=matches[0],
                    matched_alias=" ".join(normalized_tokens[start : start + length]),
                    token_start=start,
                    token_end=start + length,
                    confidence=confidence,
                    candidates=tuple(matches),
                )

        # Fallback 2: conservative edit-distance-1 fuzzy match for single-token aliases >= 4 chars
        # (never applied to short 2-3 char codes like AK/SK to prevent false positives)
        tok = normalized_tokens[start]
        if len(tok) >= 4:
            fuzzy_stores: dict[int, StoreInfo] = {}
            matched_key = tok
            for alias_key, stores in self._alias_map.items():
                if " " in alias_key or len(alias_key) < 4:
                    continue
                if abs(len(alias_key) - len(tok)) > 1:
                    continue
                if _is_edit_distance_at_most_one(tok, alias_key):
                    for st in stores:
                        fuzzy_stores[st.id] = st
                    matched_key = alias_key
            if fuzzy_stores:
                candidates = list(fuzzy_stores.values())
                confidence = "fuzzy" if len(candidates) == 1 else "ambiguous"
                return AliasMatch(
                    store=candidates[0],
                    matched_alias=matched_key,
                    token_start=start,
                    token_end=start + 1,
                    confidence=confidence,
                    candidates=tuple(candidates),
                )

        return None

    def is_ambiguous_alias(self, phrase: str) -> bool:
        norm = normalize_text(phrase)
        matches = self._alias_map.get(norm)
        return bool(matches and len(matches) > 1)

    def suggest_closest(self, spoken_phrase: str, limit: int = 5) -> list[StoreInfo]:
        """Rank closest matching customers for an unknown spoken phrase (e.g. 'muthukumar' -> Muthu, Kumar)."""
        query = normalize_text(spoken_phrase)
        if not query:
            return []
        q_compact = query.replace(" ", "")

        scored: list[tuple[float, StoreInfo]] = []
        for store in self._stores_by_id.values():
            best = 0.0
            for raw in (store.name, *store.aliases):
                alias = normalize_text(raw)
                if not alias:
                    continue
                a_compact = alias.replace(" ", "")

                # Substring containment (e.g. "muthu" in "muthukumar" or "kumar" in "muthukumar")
                if len(a_compact) >= 3 and a_compact in q_compact:
                    score = 0.72 + 0.25 * (len(a_compact) / max(len(q_compact), 1))
                elif len(q_compact) >= 3 and q_compact in a_compact:
                    score = 0.68 + 0.25 * (len(q_compact) / max(len(a_compact), 1))
                else:
                    ratio_full = SequenceMatcher(None, query, alias).ratio()
                    ratio_comp = SequenceMatcher(None, q_compact, a_compact).ratio()
                    score = max(ratio_full, ratio_comp)

                if score > best:
                    best = score

            if best >= 0.42:
                scored.append((best, store))

        scored.sort(key=lambda item: (-item[0], item[1].name.casefold()))
        return [st for _, st in scored[:limit]]
