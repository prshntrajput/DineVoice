from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field

from app.core.text import Name


class RestaurantSettings(BaseModel):
    name: str
    timezone: str
    menu_words: list[str]


def without_repeats(words: list[str]) -> list[str]:
    """'Dal' and 'dal' are one word. The first one stays, and so does the order."""
    first: dict[str, str] = {}
    for word in words:
        first.setdefault(word.casefold(), word)
    return list(first.values())


class MenuWords(BaseModel):
    # Sarvam accepts at most 50.
    words: Annotated[list[Name], Field(max_length=50), AfterValidator(without_repeats)]
