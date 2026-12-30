from datetime import date

from pydantic import BaseModel

from app.modules.usage.meter import Step


class AiToday(BaseModel):
    """Every manager can see this one, so it has no money in it."""

    limit_reached: bool
    # Recordings that are safe with us, and are read when the next day starts.
    waiting: int


class StepCost(BaseModel):
    step: Step
    calls: int
    failed: int
    rupees: float


class AiCost(BaseModel):
    """What the AI has cost this restaurant. Without tax."""

    rupees_today: float
    rupees_per_day: float  # the limit
    # This month, in the time zone of the restaurant.
    from_day: date
    to_day: date
    rupees: float
    feedbacks: int
    steps: list[StepCost]
