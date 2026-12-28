import pytest

from app.modules.extraction.evidence import is_in_transcript, missing_evidence
from app.modules.extraction.schemas import FeedbackAnalysis, Observation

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
