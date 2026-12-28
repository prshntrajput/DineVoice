"""The fixed shape of the AI's answer."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

# A fixed list, so the dashboard can count. With free text the AI could write "coffee" one day
# and "Coffee quality" the next day for the same thing.
Category = Literal[
    "food_quality",
    "drink_quality",
    "ingredient_quality",
    "consistency",
    "service",
    "waiting_time",
    "cleanliness",
    "ambience",
    "price",
    "order_accuracy",
    "other",
]
Sentiment = Literal["positive", "negative", "neutral"]


def can_be_saved(text: str) -> str:
    if "\x00" in text:
        raise ValueError("The text has an empty character that Postgres can't save.")
    return text


Words = Annotated[str, AfterValidator(can_be_saved)]


class Observation(BaseModel):
    """One separate point from the customer."""

    category: Category
    aspect: Words = Field(max_length=60)
    sentiment: Sentiment
    observation: Words = Field(max_length=300)
    evidence: Words = Field(max_length=500)


class FeedbackAnalysis(BaseModel):
    summary: Words = Field(max_length=400)
    observations: list[Observation] = Field(max_length=15)
