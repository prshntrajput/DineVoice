"""Checks that the customer really said the words that the AI quotes."""

import unicodedata

from app.modules.extraction.schemas import FeedbackAnalysis

# Hindi text can hold these two invisible characters inside a word. They change nothing for the
# reader, but the AI often leaves them out.
INVISIBLE_JOINERS = str.maketrans("", "", "\u200c\u200d")


def clean(text: str) -> str:
    """Keep only what matters for comparing: letters, Hindi vowel signs and numbers."""
    # The same Hindi letter can be stored in two ways. NFC makes them equal.
    text = unicodedata.normalize("NFC", text).translate(INVISIBLE_JOINERS).casefold()
    # L = letters, M = marks (Hindi vowel signs), N = numbers. The rest becomes a space.
    text = "".join(char if unicodedata.category(char)[0] in "LMN" else " " for char in text)
    return " ".join(text.split())


def is_in_transcript(quote: str, transcript: str) -> bool:
    words = clean(quote)
    # The spaces make sure that we match full words: "cold" is not in "scolded".
    return bool(words) and f" {words} " in f" {clean(transcript)} "


def missing_evidence(analysis: FeedbackAnalysis, transcript: str) -> list[str]:
    """Return the quotes that the customer never said."""
    return [
        observation.evidence
        for observation in analysis.observations
        if not is_in_transcript(observation.evidence, transcript)
    ]
