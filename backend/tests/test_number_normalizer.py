"""Tests for deterministic English and Tamil number normalization."""

from app.number_normalizer import parse_amount_at


def _parse(text: str, is_final: bool = True):
    tokens = text.split()
    return parse_amount_at(tokens, 0, is_final=is_final)


def test_numeric_literals():
    assert _parse("500").value == 500
    assert _parse("1,000").value == 1000
    assert _parse("₹750").value == 750
    assert _parse("Rs. 250").value == 250


def test_english_word_numbers():
    assert _parse("five hundred").value == 500
    assert _parse("four hundred").value == 400
    assert _parse("one thousand").value == 1000
    assert _parse("seven hundred and fifty").value == 750
    assert _parse("two thousand five hundred").value == 2500
    assert _parse("one lakh").value == 100000


def test_tamil_word_numbers():
    assert _parse("ஐநூறு").value == 500
    assert _parse("இருநூறு").value == 200
    assert _parse("நானூறு").value == 400
    assert _parse("ஆயிரம்").value == 1000
    assert _parse("ஆயிரத்து ஐநூறு").value == 1500
    assert _parse("எழுநூற்று ஐம்பது").value == 750
    assert _parse("ஐந்து நூறு").value == 500


def test_incomplete_partial_amounts_are_flagged():
    p = _parse("five", is_final=False)
    assert p is not None
    assert p.value == 5
    assert p.is_potentially_incomplete is True

    # Finalized "five" is accepted as ₹5
    p_final = _parse("five", is_final=True)
    assert p_final is not None
    assert p_final.value == 5
    assert p_final.is_potentially_incomplete is False

    # Tamil combining prefix is always incomplete in partial mode
    p_ta = _parse("ஐநூற்று", is_final=False)
    assert p_ta is not None
    assert p_ta.is_potentially_incomplete is True
