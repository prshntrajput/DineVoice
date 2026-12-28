"""Checks that the customer really said the words that the AI quotes."""

import unicodedata
from itertools import groupby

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


def find_in_transcript(quote: str, transcript: str) -> tuple[int, int] | None:
    """Where the quote starts and ends in the transcript, so the dashboard can mark it.

    The two texts can differ in capital letters, punctuation and invisible characters. So we
    compare cleaned words, and remember for each one where it stands in the original text.
    """
    wanted = clean(quote).split()
    words = words_with_places(transcript)
    for first in range(len(words) - len(wanted) + 1):
        candidate = words[first : first + len(wanted)]
        if wanted and [word for word, _, _ in candidate] == wanted:
            return candidate[0][1], candidate[-1][2]
    return None


def words_with_places(text: str) -> list[tuple[str, int, int]]:
    """Each word in its cleaned form, with its start and end in the original text."""
    found = []
    for is_word, characters in groupby(enumerate(text), lambda pair: belongs_to_word(pair[1])):
        places = [place for place, _ in characters]
        start, end = places[0], places[-1] + 1
        if is_word and (word := clean(text[start:end])):
            found.append((word, start, end))
    return found


def belongs_to_word(char: str) -> bool:
    return unicodedata.category(char)[0] in "LMN" or ord(char) in INVISIBLE_JOINERS


def missing_evidence(analysis: FeedbackAnalysis, transcript: str) -> list[str]:
    """Return the quotes that the customer never said."""
    return [
        observation.evidence
        for observation in analysis.observations
        if not is_in_transcript(observation.evidence, transcript)
    ]
