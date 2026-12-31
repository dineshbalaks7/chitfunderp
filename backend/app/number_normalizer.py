"""Deterministic English and Tamil number normalization with incomplete-number detection."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

_CURRENCY_CLEAN_RE = re.compile(r"^(?:rs\.?|inr|₹)+|(?:rs\.?|inr|₹|/-)$", re.IGNORECASE)
_NUMERIC_RE = re.compile(r"^\d+(?:,\d+)*(?:\.\d+)?$")

# Filler tokens that may appear after or around numbers without breaking an amount
CONNECTOR_WORDS = frozenset(
    {
        "and",
        "rupees",
        "rupee",
        "rs",
        "inr",
        "only",
        "ரூபாய்",
        "ரூபா",
        "ரூ",
        "மட்டும்",
    }
)

# English number lexicon
EN_UNITS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}

EN_TENS: dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fourty": 40,  # common speech-to-text variant
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

EN_SCALES: dict[str, int] = {
    "hundred": 100,
    "thousand": 1000,
    "lakh": 100000,
    "lakhs": 100000,
    "lac": 100000,
}

# Tamil number lexicon (covering spoken & formal forms commonly emitted by STT)
TA_UNITS: dict[str, int] = {
    "பூஜ்ஜியம்": 0,
    "ஒன்று": 1,
    "ஒன்னு": 1,
    "ஒரு": 1,
    "ஓர்": 1,
    "இரண்டு": 2,
    "ரெண்டு": 2,
    "மூன்று": 3,
    "மூணு": 3,
    "நான்கு": 4,
    "நாலு": 4,
    "ஐந்து": 5,
    "அஞ்சு": 5,
    "ஆறு": 6,
    "ஏழு": 7,
    "எட்டு": 8,
    "ஒன்பது": 9,
    "பத்து": 10,
    "பதினொன்று": 11,
    "பதினொன்னு": 11,
    "பன்னிரண்டு": 12,
    "பன்னெண்டு": 12,
    "பதிமூன்று": 13,
    "பதினான்கு": 14,
    "பதினைந்து": 15,
    "பதினாறு": 16,
    "பதினேழு": 17,
    "பதினெட்டு": 18,
    "பத்தொன்பது": 19,
    # Tanglish / romanized Tamil spoken units
    "onnu": 1,
    "onru": 1,
    "rendu": 2,
    "irandu": 2,
    "moonu": 3,
    "moondru": 3,
    "naalu": 4,
    "nangu": 4,
    "anju": 5,
    "ainthu": 5,
    "aaru": 6,
    "ezhu": 7,
    "ettu": 8,
    "ombathu": 9,
    "onbathu": 9,
    "pathu": 10,
    "patthu": 10,
}

TA_TENS: dict[str, int] = {
    "இருபது": 20,
    "இருபத்து": 20,
    "முப்பது": 30,
    "முப்பத்து": 30,
    "நாற்பது": 40,
    "நாப்பத்து": 40,
    "நாற்பத்து": 40,
    "ஐம்பது": 50,
    "அம்பது": 50,
    "ஐம்பத்து": 50,
    "அம்பத்து": 50,
    "அறுபது": 60,
    "அறுபத்து": 60,
    "எழுபது": 70,
    "எழுபத்து": 70,
    "எண்பது": 80,
    "எம்பது": 80,
    "எண்பத்து": 80,
    "தொண்ணூறு": 90,
    "தொண்ணூற்று": 90,
    # Tanglish / romanized Tamil tens
    "irubathu": 20,
    "iruvathu": 20,
    "muppathu": 30,
    "naappathu": 40,
    "narpathu": 40,
    "aimbathu": 50,
    "ambathu": 50,
    "arubathu": 60,
    "aruvathu": 60,
    "ezhubathu": 70,
    "enbathu": 80,
    "embathu": 80,
    "thonnooru": 90,
}

TA_HUNDREDS: dict[str, int] = {
    "நூறு": 100,
    "நூற்று": 100,
    "நூத்தி": 100,
    "இருநூறு": 200,
    "இருநூற்று": 200,
    "இரநூறு": 200,
    "முந்நூறு": 300,
    "முன்னூறு": 300,
    "முன்னூற்று": 300,
    "நானூறு": 400,
    "நானூற்று": 400,
    "ஐநூறு": 500,
    "அய்நூறு": 500,
    "ஐந்நூறு": 500,
    "ஐநூற்று": 500,
    "ஐந்நூற்று": 500,
    "அறுநூறு": 600,
    "அறுநூற்று": 600,
    "எழுநூறு": 700,
    "எழுநூற்று": 700,
    "எண்ணூறு": 800,
    "எண்ணூற்று": 800,
    "தொள்ளாயிரம்": 900,
    "தொள்ளாயிரத்து": 900,
    # Tanglish / romanized Tamil hundreds
    "nooru": 100,
    "nuru": 100,
    "noothi": 100,
    "irunooru": 200,
    "iranooru": 200,
    "munnooru": 300,
    "munooru": 300,
    "naanooru": 400,
    "nanooru": 400,
    "ainooru": 500,
    "ainnooru": 500,
    "aynooru": 500,
    "arunooru": 600,
    "ezhunooru": 700,
    "ennooru": 800,
    "thollayiram": 900,
}

TA_THOUSANDS: dict[str, int] = {
    "ஆயிரம்": 1000,
    "ஆயிரத்து": 1000,
    "ஆயிரத்தி": 1000,
    "இரண்டாயிரம்": 2000,
    "ரெண்டாயிரம்": 2000,
    "இரண்டாயிரத்து": 2000,
    "மூவாயிரம்": 3000,
    "மூவாயிரத்து": 3000,
    "நாலாயிரம்": 4000,
    "நான்காயிரம்": 4000,
    "ஐயாயிரம்": 5000,
    "அஞ்சாயிரம்": 5000,
    "ஐயாயிரத்து": 5000,
    "ஆறாயிரம்": 6000,
    "ஏழாயிரம்": 7000,
    "எட்டாயிரம்": 8000,
    "ஒன்பதாயிரம்": 9000,
    "பத்தாயிரம்": 10000,
    # Tanglish / romanized Tamil thousands
    "aayiram": 1000,
    "ayiram": 1000,
    "aayirathi": 1000,
    "rendayiram": 2000,
    "irandayiram": 2000,
    "moovayiram": 3000,
    "naalayiram": 4000,
    "nangayiram": 4000,
    "aiyayiram": 5000,
    "anjayiram": 5000,
    "aarayiram": 6000,
    "ezhayiram": 7000,
    "ettayiram": 8000,
    "pathayiram": 10000,
}

# Tamil combining prefixes that ALWAYS imply another number token is coming
TA_CONTINUATION_SUFFIXES = (
    "நூற்று",
    "நூத்தி",
    "ஆயிரத்து",
    "ஆயிரத்தி",
    "பத்து",
    "ற்று",
)

# Standalone Tamil words that mean "definitely more coming"
TA_INCOMPLETE_TOKENS = frozenset(
    {
        "நூற்று",
        "நூத்தி",
        "இருநூற்று",
        "முன்னூற்று",
        "நானூற்று",
        "ஐநூற்று",
        "ஐந்நூற்று",
        "அறுநூற்று",
        "எழுநூற்று",
        "எண்ணூற்று",
        "தொள்ளாயிரத்து",
        "ஆயிரத்து",
        "ஆயிரத்தி",
        "இரண்டாயிரத்து",
        "மூவாயிரத்து",
        "ஐயாயிரத்து",
        "இருபத்து",
        "முப்பத்து",
        "நாற்பத்து",
        "நாப்பத்து",
        "ஐம்பத்து",
        "அம்பத்து",
        "அறுபத்து",
        "எழுபத்து",
        "எண்பத்து",
        "தொண்ணூற்று",
        "ஒரு",
        "ஓர்",
    }
)

ALL_NUMBER_WORDS = (
    set(EN_UNITS)
    | set(EN_TENS)
    | set(EN_SCALES)
    | set(TA_UNITS)
    | set(TA_TENS)
    | set(TA_HUNDREDS)
    | set(TA_THOUSANDS)
)

# Values that, if they are the LAST token of a *partial* transcript, might still
# be followed by "hundred", "thousand", or a units word (e.g., "AK five" -> "hundred").
POTENTIALLY_CONTINUING_WORD_TOKENS = (
    set(EN_UNITS)
    | set(EN_TENS)
    | {"hundred", "thousand", "lakh", "lakhs", "lac"}
    | set(TA_UNITS)
    | set(TA_TENS)
    | set(TA_HUNDREDS)
    | set(TA_THOUSANDS)
)


@dataclass(frozen=True)
class ParsedAmount:
    value: int
    tokens_consumed: int
    is_potentially_incomplete: bool = False
    has_word_number: bool = False
    raw_tokens: tuple[str, ...] = ()


def _clean_token(token: str) -> str:
    norm = unicodedata.normalize("NFC", token).strip().casefold()
    norm = _CURRENCY_CLEAN_RE.sub("", norm).strip()
    return norm


def is_number_token(token: str) -> bool:
    cleaned = _clean_token(token)
    if not cleaned:
        return False
    if _NUMERIC_RE.match(cleaned):
        return True
    return cleaned in ALL_NUMBER_WORDS


def _parse_numeric_literal(cleaned: str) -> Optional[int]:
    if not _NUMERIC_RE.match(cleaned):
        return None
    try:
        num = float(cleaned.replace(",", ""))
        if num < 0:
            return None
        return int(round(num))
    except ValueError:
        return None


def parse_amount_at(tokens: list[str], start: int, is_final: bool) -> Optional[ParsedAmount]:
    """Parse an English, Tamil, or numeric amount starting at `tokens[start]`.

    Uses `is_final` to mark partial trailing spoken numbers as `is_potentially_incomplete`
    so the parser does not prematurely finalize e.g. 'AK five' as ₹5 when 'hundred' may follow.
    """
    if start >= len(tokens):
        return None

    total = 0
    current = 0
    consumed = 0
    saw_value = False
    has_word_number = False
    last_cleaned = ""
    raw_used: list[str] = []

    i = start
    while i < len(tokens):
        raw_tok = tokens[i]
        cleaned = _clean_token(raw_tok)
        if not cleaned:
            i += 1
            consumed += 1
            continue

        # Handle connector words like "and" inside "one hundred and fifty", or trailing "rupees"
        if cleaned in CONNECTOR_WORDS:
            if saw_value:
                if cleaned == "and":
                    # Only consume 'and' if another number word follows
                    if i + 1 < len(tokens) and is_number_token(tokens[i + 1]):
                        i += 1
                        consumed += 1
                        continue
                    break
                # Consume trailing currency unit words like "rupees" / "ரூபாய்"
                i += 1
                consumed += 1
                raw_used.append(raw_tok)
                if cleaned in {"rupees", "rupee", "rs", "inr", "only", "ரூபாய்", "ரூபா", "ரூ", "மட்டும்"}:
                    # Currency word terminates the amount cleanly
                    return ParsedAmount(
                        value=total + current,
                        tokens_consumed=consumed,
                        is_potentially_incomplete=False,
                        has_word_number=has_word_number,
                        raw_tokens=tuple(raw_used),
                    )
                continue
            else:
                # Leading "rs" / "rupees" / "₹" before a number
                if i + 1 < len(tokens) and is_number_token(tokens[i + 1]):
                    i += 1
                    consumed += 1
                    raw_used.append(raw_tok)
                    continue
                return None

        # Numeric literal (e.g., "500", "1,000", "750")
        lit = _parse_numeric_literal(cleaned)
        if lit is not None:
            if not saw_value:
                current = lit
                saw_value = True
                last_cleaned = cleaned
                raw_used.append(raw_tok)
                i += 1
                consumed += 1
                continue
            # Support "5 hundred", "2 thousand"
            break

        # English units / teens
        if cleaned in EN_UNITS:
            val = EN_UNITS[cleaned]
            # Avoid merging two independent standalone numbers back-to-back
            if saw_value and current > 0 and current < 20 and last_cleaned in EN_UNITS:
                break
            current += val
            saw_value = True
            has_word_number = True
            last_cleaned = cleaned
            raw_used.append(raw_tok)
            i += 1
            consumed += 1
            continue

        # English tens
        if cleaned in EN_TENS:
            if saw_value and current > 0 and current < 100 and (last_cleaned in EN_TENS or last_cleaned in EN_UNITS):
                break
            current += EN_TENS[cleaned]
            saw_value = True
            has_word_number = True
            last_cleaned = cleaned
            raw_used.append(raw_tok)
            i += 1
            consumed += 1
            continue

        # English scales
        if cleaned in EN_SCALES:
            scale = EN_SCALES[cleaned]
            if scale == 100:
                current = (current or 1) * 100
            else:
                total += (current or 1) * scale
                current = 0
            saw_value = True
            has_word_number = True
            last_cleaned = cleaned
            raw_used.append(raw_tok)
            i += 1
            consumed += 1
            continue

        # Tamil thousands
        if cleaned in TA_THOUSANDS:
            val = TA_THOUSANDS[cleaned]
            if current > 0 and current < 1000 and val == 1000:
                total += current * 1000
                current = 0
            else:
                total += current + val
                current = 0
            saw_value = True
            has_word_number = True
            last_cleaned = cleaned
            raw_used.append(raw_tok)
            i += 1
            consumed += 1
            continue

        # Tamil hundreds
        if cleaned in TA_HUNDREDS:
            val = TA_HUNDREDS[cleaned]
            if current > 0 and current < 10 and val == 100:
                current = current * 100
            else:
                current += val
            saw_value = True
            has_word_number = True
            last_cleaned = cleaned
            raw_used.append(raw_tok)
            i += 1
            consumed += 1
            continue

        # Tamil tens
        if cleaned in TA_TENS:
            current += TA_TENS[cleaned]
            saw_value = True
            has_word_number = True
            last_cleaned = cleaned
            raw_used.append(raw_tok)
            i += 1
            consumed += 1
            continue

        # Tamil units
        if cleaned in TA_UNITS:
            val = TA_UNITS[cleaned]
            # Avoid merging two independent standalone Tamil units
            if saw_value and current > 0 and current < 20 and last_cleaned in TA_UNITS:
                break
            current += val
            saw_value = True
            has_word_number = True
            last_cleaned = cleaned
            raw_used.append(raw_tok)
            i += 1
            consumed += 1
            continue

        # Token is not part of this number
        break

    if not saw_value:
        return None

    value = total + current
    at_end_of_buffer = i >= len(tokens)

    # Determine if this amount might still be incomplete while speaking
    incomplete = False
    if last_cleaned in TA_INCOMPLETE_TOKENS:
        incomplete = True
    elif not is_final and at_end_of_buffer:
        # In a partial transcript, a trailing word number like "five" or "five hundred"
        # may continue with "hundred" / "thousand" / "fifty" in the next partial event.
        if has_word_number and last_cleaned in POTENTIALLY_CONTINUING_WORD_TOKENS:
            incomplete = True
        # Even a small trailing digit like "5" could become "500" or "5 hundred" in partial speech
        elif not has_word_number and value < 100:
            incomplete = True

    return ParsedAmount(
        value=value,
        tokens_consumed=consumed,
        is_potentially_incomplete=incomplete,
        has_word_number=has_word_number,
        raw_tokens=tuple(raw_used),
    )
