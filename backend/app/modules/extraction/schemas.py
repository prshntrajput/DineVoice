"""The fixed shape of the AI's answer."""

from typing import Literal

from pydantic import BaseModel, Field

from app.core.text import SafeText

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


class Observation(BaseModel):
    """One separate point from the customer."""

    category: Category
    aspect: SafeText = Field(max_length=60)
    sentiment: Sentiment
    observation: SafeText = Field(max_length=300)
    evidence: SafeText = Field(max_length=500)


class FeedbackAnalysis(BaseModel):
    summary: SafeText = Field(max_length=400)
    observations: list[Observation] = Field(max_length=15)
