import pytest

from app.modules.extraction.evidence import (
    clean,
    find_in_transcript,
    is_in_transcript,
    missing_evidence,
)
from app.modules.extraction.schemas import FeedbackAnalysis, Observation
from evals.golden_set import load_examples

TRANSCRIPT = "Dal बहुत नमकीन थी, but the waiter was VERY polite. उसने हमें scolded नहीं किया!"


@pytest.mark.parametrize(
    "quote",
    [
        "Dal बहुत नमकीन थी",
        "dal बहुत नमकीन थी.",  # other capital letters and punctuation
        "the waiter was very polite",
        "थी but the",  # a comma stands between the words in the transcript
    ],
)
def test_real_quotes_are_accepted(quote: str) -> None:
    assert is_in_transcript(quote, TRANSCRIPT)


@pytest.mark.parametrize(
    "quote",
    [
        "the food was cold",  # invented
        "The dal was very salty",  # translated, not copied
        "Dal नमकीन थी",  # a word is missing
        "Dal बहुत नमकीन था",  # another vowel sign is another word
        "cold",  # only a part of "scolded"
        "",
        "...",
    ],
)
def test_changed_or_invented_quotes_are_refused(quote: str) -> None:
    assert not is_in_transcript(quote, TRANSCRIPT)


def test_same_hindi_letter_stored_in_two_ways() -> None:
    one_character = "\u095e"  # फ़
    two_characters = "\u092b\u093c"  # फ and a dot

    assert is_in_transcript(f"का{one_character}ी", f"का{two_characters}ी अच्छी थी")


def test_invisible_joiner_inside_a_word_does_not_matter() -> None:
    assert is_in_transcript("क्या बात है", "क्\u200dया बात है")


def test_returns_only_the_invented_quotes() -> None:
    def point(evidence: str) -> Observation:
        return Observation(
            category="other", aspect="x", sentiment="neutral", observation="x", evidence=evidence
        )

    analysis = FeedbackAnalysis(
        summary="x", observations=[point("waiter was very polite"), point("coffee was cold")]
    )

    assert missing_evidence(analysis, TRANSCRIPT) == ["coffee was cold"]


@pytest.mark.parametrize(
    ("quote", "marked"),
    [
        ("dal बहुत नमकीन थी", "Dal बहुत नमकीन थी"),
        ("THE waiter was very polite.", "the waiter was VERY polite"),
        ("थी but the", "थी, but the"),  # the comma between the words is marked too
        ("scolded नहीं किया", "scolded नहीं किया"),
    ],
)
def test_the_place_of_a_quote(quote: str, marked: str) -> None:
    place = find_in_transcript(quote, TRANSCRIPT)
    assert place is not None
    assert TRANSCRIPT[slice(*place)] == marked


def test_the_place_in_text_that_is_stored_in_another_way() -> None:
    # The same words, but with an invisible joiner, two-part letters and an emoji before them.
    transcript = "😀😀 पक्\u200dका फ\u093cल cafe\u0301 था"
    place = find_in_transcript("पक्का फ़ल café", transcript)
    assert place is not None
    assert transcript[slice(*place)] == "पक्\u200dका फ\u093cल cafe\u0301"


@pytest.mark.parametrize("quote", ["cold", "the food was cold", "", "..."])
def test_no_place_for_words_that_were_not_said(quote: str) -> None:
    assert find_in_transcript(quote, TRANSCRIPT) is None


def test_every_real_quote_has_a_place() -> None:
    """If a quote passes the evidence check, the dashboard must be able to mark it."""
    for example in load_examples():
        words = clean(example.transcript).split()
        for start in range(len(words)):
            quote = " ".join(words[start : start + 4])
            assert is_in_transcript(quote, example.transcript)
            place = find_in_transcript(quote, example.transcript)
            assert place is not None, (example.id, quote)
            assert clean(example.transcript[slice(*place)]) == quote
