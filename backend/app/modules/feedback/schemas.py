"""What comes into the feedback API and what goes out."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class UploadFields(BaseModel):
    """The form fields next to the audio."""

    # The tablet makes one ID for each recording and sends the same one when it tries again.
    client_submission_id: UUID
    # Which privacy notice the customer agreed to.
    consent_version: str = Field(pattern=r"^v\d{1,3}$")


ReviewStatus = Literal["queued", "done"]


class ReviewAnswer(BaseModel):
    feedback_id: UUID
    status: ReviewStatus


class UploadAnswer(BaseModel):
    feedback_id: UUID
    status: Literal["queued"] = "queued"
