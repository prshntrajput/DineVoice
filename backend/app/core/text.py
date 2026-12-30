"""Text from outside: from people who type, and from the AI."""

import unicodedata
from typing import Annotated

from pydantic import AfterValidator, Field, StringConstraints


def can_be_saved(text: str) -> str:
    if "\x00" in text:
        raise ValueError("The text has an empty character that Postgres can't save.")
    return text


SafeText = Annotated[str, AfterValidator(can_be_saved)]
# For names that people type in the settings.
Name = Annotated[
    SafeText, StringConstraints(strip_whitespace=True), Field(min_length=1, max_length=50)
]


def has_only_latin_letters(text: str) -> bool:
    """English and names like "crème brûlée" are fine. Hindi letters are not."""
    return all(unicodedata.name(char, "").startswith("LATIN") for char in text if char.isalpha())


def without_tags(text: str) -> str:
    """Nobody can close our <transcript> tag early and write text outside of it."""
    return text.replace("<", " ").replace(">", " ")


def one_line(text: str) -> str:
    """What came from outside can't look like a new line of ours, or close our tags."""
    return " ".join(without_tags(text).split())


def tagged(name: str, lines: list[str]) -> str:
    return "\n".join([f"<{name}>", *lines, f"</{name}>"])


def with_problems(message: str, problems: list[str]) -> str:
    """Shows the AI what was wrong with its last answer, so it can fix exactly that."""
    if not problems:
        return message
    lines = [f"- {one_line(problem)}" for problem in problems]
    intro = "Your last answer had these problems. Answer again and fix them."
    return f"{message}\n\n{intro}\n{tagged('problems', lines)}"
