"""Deterministic stateful incremental store-amount transaction parser.

Key invariants:
- Never uses an LLM.
- Processes each utterance incrementally rather than reparsing earlier finalized utterances.
- Handles partial, revised, and finalized transcripts without duplicating entries.
- Allows legitimate repeated collections for the same store (keyed by utterance & token span,
  NOT by store_id + amount).
- Holds incomplete trailing amounts (e.g., 'AK five') in provisional/pending state until
  more tokens or finalization arrive.
- Routes unknown or ambiguous stores to the review queue and continues parsing subsequent pairs.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Optional

from app.models import CollectionEntry, TransactionStatus, UnknownCandidate, UnknownEntry, utc_now_iso
from app.number_normalizer import ParsedAmount, is_number_token, parse_amount_at
from app.store_registry import AliasMatch, StoreRegistry, normalize_text
from app.transcript_buffer import BufferUpdate

_SPLIT_TOKEN_RE = re.compile(r"[^\s,;:|]+")
_TRAILING_PUNCT_RE = re.compile(r"^[\"'()\[\]{}.,;:!?₹\-]+|[\"'()\[\]{}.,;:!?₹\-]+$")
_SINGLE_ASCII_LETTER_RE = re.compile(r"^[A-Za-z]$")
_TAMIL_SECTION_RE = re.compile(r"^[\u0B80-\u0BFF][\u0BBE-\u0BCD]?$")
_LETTER_DIGIT_BOUNDARY_RE = re.compile(r"(?<=[A-Za-z\u0B80-\u0BFF])(?=\d)|(?<=\d)(?=[A-Za-z\u0B80-\u0BFF])")

# Spoken English letter names emitted by STT for trailing section codes (e.g. "AK 500 dee" -> "D")
_SPOKEN_LETTER_TO_SECTION: dict[str, str] = {
    "ay": "A",
    "ey": "A",
    "eh": "A",
    "bee": "B",
    "be": "B",
    "cee": "C",
    "see": "C",
    "sea": "C",
    "dee": "D",
    "ee": "E",
    "eff": "F",
    "gee": "G",
    "aitch": "H",
    "jay": "J",
    "kay": "K",
    "ell": "L",
    "em": "M",
    "en": "N",
    "oh": "O",
    "pee": "P",
    "cue": "Q",
    "queue": "Q",
    "are": "R",
    "ess": "S",
    "tee": "T",
    "tea": "T",
    "vee": "V",
    "ex": "X",
    "why": "Y",
    "zee": "Z",
    "zed": "Z",
}


def _normalize_section_token(raw_tok: str) -> Optional[str]:
    """Return normalized section code (e.g. 'D' or 'அ') if token is a section code, else None."""
    cleaned = _TRAILING_PUNCT_RE.sub("", raw_tok).strip()
    if _SINGLE_ASCII_LETTER_RE.match(cleaned):
        return cleaned.upper()
    if _TAMIL_SECTION_RE.match(cleaned):
        return cleaned
    mapped = _SPOKEN_LETTER_TO_SECTION.get(cleaned.casefold())
    if mapped is not None:
        return mapped
    return None

# Spoken filler words ignored between commands
FILLER_WORDS = frozenset(
    {
        "and",
        "then",
        "next",
        "also",
        "plus",
        "rupees",
        "rupee",
        "rs",
        "inr",
        "only",
        "paid",
        "gave",
        "give",
        "collection",
        "collect",
        "received",
        "entry",
        "அப்புறம்",
        "அடுத்தது",
        "மேலும்",
        "ரூபாய்",
        "ரூபா",
        "ரூ",
        "மட்டும்",
        "கொடுத்தார்",
        "வந்தது",
        "பணம்",
    }
)


@dataclass
class ParseResult:
    utterance_idx: int
    is_final: bool
    upserted_entries: list[CollectionEntry] = field(default_factory=list)
    removed_entry_ids: list[str] = field(default_factory=list)
    upserted_unknowns: list[UnknownEntry] = field(default_factory=list)
    removed_unknown_ids: list[str] = field(default_factory=list)
    pending_text: str = ""


def _tokenize(text: str) -> tuple[list[str], list[str]]:
    """Split text into (raw_tokens, normalized_tokens), separating glued codes like 'AK500D'."""
    raw_tokens: list[str] = []
    norm_tokens: list[str] = []
    for match in _SPLIT_TOKEN_RE.finditer(text):
        raw = _TRAILING_PUNCT_RE.sub("", match.group(0))
        if not raw:
            continue
        # Split glued letter<->digit boundaries (e.g. "AK500D" -> ["AK", "500", "D"])
        sub_chunks = [c for c in _LETTER_DIGIT_BOUNDARY_RE.split(raw) if c]
        for chunk in sub_chunks:
            norm = normalize_text(chunk)
            if not norm:
                continue
            parts = norm.split(" ")
            raw_parts = [p for p in re.split(r"[\-/]+", chunk) if p] if len(parts) > 1 else [chunk]
            if len(raw_parts) == len(parts):
                raw_tokens.extend(raw_parts)
                norm_tokens.extend(parts)
            else:
                raw_tokens.append(chunk)
                norm_tokens.append(norm)
    return raw_tokens, norm_tokens


class _CandidateSpan:
    __slots__ = ("kind", "token_start", "token_end", "entry", "unknown")

    def __init__(
        self,
        kind: str,  # "entry" | "unknown"
        token_start: int,
        token_end: int,
        entry: Optional[CollectionEntry] = None,
        unknown: Optional[UnknownEntry] = None,
    ) -> None:
        self.kind = kind
        self.token_start = token_start
        self.token_end = token_end
        self.entry = entry
        self.unknown = unknown


class IncrementalTransactionParser:
    """Stateful parser maintaining per-utterance spans for zero-duplication incremental updates."""

    def __init__(self, registry: StoreRegistry) -> None:
        self.registry = registry
        # Maps utterance_idx -> {slot_index: existing_id}
        self._entry_ids_by_utt: dict[int, list[str]] = {}
        self._unknown_ids_by_utt: dict[int, list[str]] = {}
        self._finalized_utts: set[int] = set()
        # Keep stable IDs mapped by ID for updates
        self._entry_cache: dict[str, CollectionEntry] = {}
        self._unknown_cache: dict[str, UnknownEntry] = {}

    def reset(self) -> None:
        self._entry_ids_by_utt.clear()
        self._unknown_ids_by_utt.clear()
        self._finalized_utts.clear()
        self._entry_cache.clear()
        self._unknown_cache.clear()

    def process_update(
        self,
        update: BufferUpdate,
        detection_latency_ms: Optional[float] = None,
    ) -> ParseResult:
        """Parse only the updated utterance and reconcile its provisional/final entries."""
        utt_idx = update.utterance_idx
        result = ParseResult(utterance_idx=utt_idx, is_final=update.is_final)

        # Already finalized or exact duplicate — skip completely
        if update.is_duplicate or utt_idx in self._finalized_utts:
            return result

        raw_tokens, norm_tokens = _tokenize(update.text)
        if not norm_tokens:
            # Remove any previous provisional items for this utterance if text became empty
            self._reconcile_entries(utt_idx, [], result)
            self._reconcile_unknowns(utt_idx, [], result)
            if update.is_final:
                self._finalized_utts.add(utt_idx)
            return result

        entries: list[CollectionEntry] = []
        unknowns: list[UnknownEntry] = []
        pending_tokens: list[str] = []

        i = 0
        n = len(norm_tokens)
        while i < n:
            tok = norm_tokens[i]

            if tok in FILLER_WORDS:
                i += 1
                continue

            # 1. Try matching a known store alias at position i (skip exact number/filler words
            #    so fuzzy matching never accidentally captures e.g. "five" or "zero")
            match: Optional[AliasMatch] = (
                None if is_number_token(tok) else self.registry.match_at(norm_tokens, i)
            )
            if match is not None:
                amt_start = match.token_end
                # Skip filler words directly between store name and amount (e.g. "AK rupees 500")
                while amt_start < n and norm_tokens[amt_start] in {"rupees", "rupee", "rs", "inr", "ரூபாய்", "ரூபா", "ரூ"}:
                    amt_start += 1

                if amt_start >= n:
                    # Store heard, waiting for amount
                    if not update.is_final:
                        pending_tokens = raw_tokens[i:]
                    else:
                        unknowns.append(
                            UnknownEntry(
                                id=self._next_id("unk"),
                                spoken_name=" ".join(raw_tokens[match.token_start : match.token_end]),
                                amount=None,
                                raw_text=" ".join(raw_tokens[match.token_start : n]),
                                reason="Missing amount after store name",
                                utterance_idx=utt_idx,
                                token_start=match.token_start,
                                token_end=match.token_end,
                            )
                        )
                    break

                parsed_amt: Optional[ParsedAmount] = parse_amount_at(
                    norm_tokens, amt_start, is_final=update.is_final
                )
                if parsed_amt is None:
                    # Could not parse an amount right after the store alias.
                    # If another store immediately follows, mark this one missing amount and continue.
                    next_match = self.registry.match_at(norm_tokens, amt_start)
                    if next_match is not None:
                        unknowns.append(
                            UnknownEntry(
                                id=self._next_id("unk"),
                                spoken_name=" ".join(raw_tokens[match.token_start : match.token_end]),
                                amount=None,
                                raw_text=" ".join(raw_tokens[match.token_start : amt_start]),
                                reason="Missing amount before next store",
                                utterance_idx=utt_idx,
                                token_start=match.token_start,
                                token_end=match.token_end,
                            )
                        )
                        i = amt_start
                        continue

                    # Unknown token between store and possible amount (e.g., ambiguous word)
                    if not update.is_final:
                        pending_tokens = raw_tokens[i:]
                        break

                    unknowns.append(
                        UnknownEntry(
                            id=self._next_id("unk"),
                            spoken_name=" ".join(raw_tokens[match.token_start : match.token_end]),
                            amount=None,
                            raw_text=" ".join(raw_tokens[match.token_start : min(n, amt_start + 1)]),
                            reason=f"Invalid or ambiguous amount: '{raw_tokens[amt_start]}'",
                            utterance_idx=utt_idx,
                            token_start=match.token_start,
                            token_end=min(n, amt_start + 1),
                        )
                    )
                    i = amt_start + 1
                    continue

                amt_end = amt_start + parsed_amt.tokens_consumed

                # Optional trailing section code (e.g., "AK 500 D", "AK 500 dee", or "Arun 400 அ")
                section_code: Optional[str] = None
                entry_end = amt_end
                if (
                    amt_end < n
                    and not parsed_amt.is_potentially_incomplete
                    and norm_tokens[amt_end] not in FILLER_WORDS
                    and not is_number_token(norm_tokens[amt_end])
                    and self.registry.match_at(norm_tokens, amt_end) is None
                ):
                    parsed_sec = _normalize_section_token(raw_tokens[amt_end])
                    if parsed_sec is not None:
                        section_code = parsed_sec
                        entry_end = amt_end + 1

                raw_span = " ".join(raw_tokens[match.token_start : entry_end])

                # Hold back incomplete trailing spoken numbers during partial transcripts
                # e.g., "AK five" must NOT emit ₹5 because "hundred" may arrive next!
                if parsed_amt.is_potentially_incomplete and not update.is_final:
                    pending_tokens = raw_tokens[match.token_start : amt_end]
                    break

                if parsed_amt.value <= 0:
                    unknowns.append(
                        UnknownEntry(
                            id=self._next_id("unk"),
                            spoken_name=" ".join(raw_tokens[match.token_start : match.token_end]),
                            amount=parsed_amt.value,
                            raw_text=raw_span,
                            reason="Amount must be greater than zero",
                            utterance_idx=utt_idx,
                            token_start=match.token_start,
                            token_end=entry_end,
                        )
                    )
                    i = entry_end
                    continue

                resolved_store = match.store
                resolved_confidence = match.confidence

                # If same name exists in multiple groups, use spoken group code to auto-disambiguate
                if resolved_confidence == "ambiguous" and section_code and match.candidates:
                    sec_norm = normalize_text(section_code)
                    sec_matches = [
                        c
                        for c in match.candidates
                        if c.section and normalize_text(c.section) == sec_norm
                    ]
                    if len(sec_matches) == 1:
                        resolved_store = sec_matches[0]
                        resolved_confidence = "exact"

                if resolved_confidence == "ambiguous":
                    cand_list = [
                        UnknownCandidate(
                            store_id=c.id,
                            store_name=c.name,
                            section=c.section,
                            store_code=c.store_code,
                        )
                        for c in (match.candidates or (match.store,))
                    ]
                    groups_label = ", ".join(
                        sorted({c.section for c in cand_list if c.section})
                    )
                    reason = (
                        f"Same name exists in multiple groups ({groups_label}) — confirm which group"
                        if groups_label
                        else "Ambiguous store alias matches multiple stores"
                    )
                    unknowns.append(
                        UnknownEntry(
                            id=self._next_id("unk"),
                            spoken_name=" ".join(raw_tokens[match.token_start : match.token_end]),
                            amount=parsed_amt.value,
                            section=section_code,
                            raw_text=raw_span,
                            reason=reason,
                            utterance_idx=utt_idx,
                            token_start=match.token_start,
                            token_end=entry_end,
                            candidates=cand_list,
                        )
                    )
                    i = entry_end
                    continue

                # Determine provisional vs finalized status:
                # An entry is finalized when the utterance is finalized OR another complete command
                # already follows it in the same utterance.
                has_more_tokens_after = entry_end < n
                status: TransactionStatus = (
                    "finalized" if (update.is_final or has_more_tokens_after) else "provisional"
                )

                entries.append(
                    CollectionEntry(
                        id=self._next_id("tx"),
                        store_id=resolved_store.id,
                        store_name=resolved_store.name,
                        matched_alias=" ".join(raw_tokens[match.token_start : match.token_end]),
                        amount=parsed_amt.value,
                        section=section_code or resolved_store.section,
                        raw_text=raw_span,
                        utterance_idx=utt_idx,
                        token_start=match.token_start,
                        token_end=entry_end,
                        status=status,
                        confidence=resolved_confidence,
                        detection_latency_ms=round(detection_latency_ms, 2)
                        if detection_latency_ms is not None
                        else None,
                    )
                )
                i = entry_end
                continue

            # 2. No known store match at i. Check if this looks like an unknown store name
            #    followed by an amount (e.g., "Ganesh 300 Muthu 200").
            if not is_number_token(tok):
                name_start = i
                j = i + 1
                # Collect up to 3 tokens of unknown store name until a number or known store appears
                while j < n and (j - name_start) < 3:
                    if is_number_token(norm_tokens[j]):
                        break
                    if norm_tokens[j] in FILLER_WORDS:
                        break
                    if self.registry.match_at(norm_tokens, j) is not None:
                        break
                    j += 1

                if j < n and is_number_token(norm_tokens[j]):
                    parsed_amt = parse_amount_at(norm_tokens, j, is_final=update.is_final)
                    if parsed_amt is not None:
                        amt_end = j + parsed_amt.tokens_consumed
                        if parsed_amt.is_potentially_incomplete and not update.is_final:
                            pending_tokens = raw_tokens[name_start:amt_end]
                            break
                        spoken_name = " ".join(raw_tokens[name_start:j])
                        raw_span = " ".join(raw_tokens[name_start:amt_end])
                        closest = self.registry.suggest_closest(spoken_name, limit=5)
                        cand_list = [
                            UnknownCandidate(
                                store_id=c.id,
                                store_name=c.name,
                                section=c.section,
                                store_code=c.store_code,
                            )
                            for c in closest
                        ]
                        unknowns.append(
                            UnknownEntry(
                                id=self._next_id("unk"),
                                spoken_name=spoken_name,
                                amount=parsed_amt.value if parsed_amt.value > 0 else None,
                                section=None,
                                raw_text=raw_span,
                                reason=(
                                    "Not an exact match — pick closest customer below"
                                    if cand_list
                                    else "Unknown customer name"
                                ),
                                utterance_idx=utt_idx,
                                token_start=name_start,
                                token_end=amt_end,
                                candidates=cand_list,
                            )
                        )
                        i = amt_end
                        continue

                # If unknown word is at the tail of a partial transcript, hold it in pending
                if not update.is_final and j == n:
                    pending_tokens = raw_tokens[name_start:n]
                    break

                # Otherwise advance past unknown token cleanly so subsequent stores still match
                i += 1
                continue

            # 3. Orphan number with no preceding store name
            parsed_amt = parse_amount_at(norm_tokens, i, is_final=update.is_final)
            if parsed_amt is not None:
                amt_end = i + parsed_amt.tokens_consumed
                if update.is_final:
                    unknowns.append(
                        UnknownEntry(
                            id=self._next_id("unk"),
                            spoken_name="Unassigned",
                            amount=parsed_amt.value if parsed_amt.value > 0 else None,
                            raw_text=" ".join(raw_tokens[i:amt_end]),
                            reason="Amount spoken without a store name",
                            utterance_idx=utt_idx,
                            token_start=i,
                            token_end=amt_end,
                        )
                    )
                i = amt_end
            else:
                i += 1

        # Reconcile stable IDs for this utterance so revisions update in place without duplicates
        self._reconcile_entries(utt_idx, entries, result)
        self._reconcile_unknowns(utt_idx, unknowns, result)
        result.pending_text = " ".join(pending_tokens)

        if update.is_final:
            self._finalized_utts.add(utt_idx)

        return result

    def _reconcile_entries(
        self,
        utt_idx: int,
        new_entries: list[CollectionEntry],
        result: ParseResult,
    ) -> None:
        old_ids = self._entry_ids_by_utt.get(utt_idx, [])
        reconciled_ids: list[str] = []

        for idx, entry in enumerate(new_entries):
            if idx < len(old_ids):
                stable_id = old_ids[idx]
                prev = self._entry_cache.get(stable_id)
                entry.id = stable_id
                if prev is not None:
                    entry.created_at = prev.created_at
                    if (
                        prev.store_id == entry.store_id
                        and prev.amount == entry.amount
                        and prev.status == entry.status
                        and prev.raw_text == entry.raw_text
                    ):
                        # Unchanged — keep ID, avoid redundant upsert
                        reconciled_ids.append(stable_id)
                        continue
                    entry.updated_at = utc_now_iso()
            self._entry_cache[entry.id] = entry
            reconciled_ids.append(entry.id)
            result.upserted_entries.append(entry)

        # Any trailing old provisional entries that disappeared during revision are removed
        for stale_id in old_ids[len(new_entries) :]:
            self._entry_cache.pop(stale_id, None)
            result.removed_entry_ids.append(stale_id)

        self._entry_ids_by_utt[utt_idx] = reconciled_ids

    def _reconcile_unknowns(
        self,
        utt_idx: int,
        new_unknowns: list[UnknownEntry],
        result: ParseResult,
    ) -> None:
        old_ids = self._unknown_ids_by_utt.get(utt_idx, [])
        reconciled_ids: list[str] = []

        for idx, unk in enumerate(new_unknowns):
            if idx < len(old_ids):
                stable_id = old_ids[idx]
                prev = self._unknown_cache.get(stable_id)
                unk.id = stable_id
                if prev is not None:
                    unk.created_at = prev.created_at
                    if (
                        prev.spoken_name == unk.spoken_name
                        and prev.amount == unk.amount
                        and prev.reason == unk.reason
                    ):
                        reconciled_ids.append(stable_id)
                        continue
            self._unknown_cache[unk.id] = unk
            reconciled_ids.append(unk.id)
            result.upserted_unknowns.append(unk)

        for stale_id in old_ids[len(new_unknowns) :]:
            self._unknown_cache.pop(stale_id, None)
            result.removed_unknown_ids.append(stale_id)

        self._unknown_ids_by_utt[utt_idx] = reconciled_ids

    @staticmethod
    def _next_id(prefix: str) -> str:
        return f"{prefix}_{uuid.uuid4().hex[:10]}"
