"""What comes into the tablets API and what goes out."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.text import Name

TabletStatus = Literal["waiting", "paired", "code_expired"]


class NewTablet(BaseModel):
    name: Name


class PairCode(BaseModel):
    id: UUID
    code: str
    works_for_minutes: int


class PairInput(BaseModel):
    code: str = Field(max_length=20)


class Tablet(BaseModel):
    id: UUID
    name: str
    status: TabletStatus


class ThisTablet(BaseModel):
    """What the recording screen needs to know."""

    name: str
    restaurant: str
    # The tablet writes this on recordings that wait for the internet. If it is paired with another
    # restaurant meanwhile, they must not go there.
    restaurant_id: UUID
