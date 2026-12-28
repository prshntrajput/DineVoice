"""Text from outside that goes into the database."""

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
