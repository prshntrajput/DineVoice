from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.core.api import ErrorAnswer
from app.dependencies import (
    CurrentUser,
    FeedbackReaderDep,
    FeedbackServiceDep,
    ReviewServiceDep,
    SettingsDep,
    UploadingDevice,
)
from app.modules.extraction.schemas import FeedbackAnalysis
from app.modules.feedback.schemas import (
    AudioLink,
    FeedbackDetail,
    FeedbackFilter,
    FeedbackPage,
    ReviewAnswer,
    UploadAnswer,
    UploadFields,
)
from app.modules.feedback.upload import read_upload

router = APIRouter(prefix="/feedback", tags=["feedback"])


def form_for_the_docs() -> dict[str, Any]:
    """We read the form by hand, so FastAPI can't see it. The web app needs it for its types."""
    schema = UploadFields.model_json_schema()
    schema["properties"]["audio"] = {"type": "string", "format": "binary"}
    schema["required"].append("audio")
    return {
        "requestBody": {"required": True, "content": {"multipart/form-data": {"schema": schema}}}
    }


@router.post(
    "",
    status_code=202,
    openapi_extra=form_for_the_docs(),
    responses={status: {"model": ErrorAnswer} for status in (401, 413, 415, 422, 429, 503)},
)
async def upload_feedback(
    request: Request,
    device: UploadingDevice,
    service: FeedbackServiceDep,
    settings: SettingsDep,
) -> UploadAnswer:
    """202 means: your recording is safe with us, and we work on it later."""
    fields, audio = await read_upload(request, settings.max_upload_bytes)
    feedback_id = await service.save_recording(
        device, fields.client_submission_id, fields.consent_version, audio
    )
    return UploadAnswer(feedback_id=feedback_id)


@router.get("", responses={status: {"model": ErrorAnswer} for status in (401, 422)})
async def list_feedback(
    wanted: Annotated[FeedbackFilter, Query()], user: CurrentUser, reader: FeedbackReaderDep
) -> FeedbackPage:
    return await reader.list(user.restaurant_id, wanted)


@router.get(
    "/{feedback_id}", responses={status: {"model": ErrorAnswer} for status in (401, 404, 422)}
)
async def get_feedback(
    feedback_id: UUID, user: CurrentUser, reader: FeedbackReaderDep
) -> FeedbackDetail:
    return await reader.detail(user.restaurant_id, feedback_id)


@router.get(
    "/{feedback_id}/audio", responses={status: {"model": ErrorAnswer} for status in (401, 404, 422)}
)
async def get_audio_link(
    feedback_id: UUID, user: CurrentUser, reader: FeedbackReaderDep
) -> AudioLink:
    return await reader.audio_link(user.restaurant_id, feedback_id)


@router.put(
    "/{feedback_id}/review",
    responses={status: {"model": ErrorAnswer} for status in (401, 404, 409, 422)},
)
async def approve_review(
    feedback_id: UUID, corrected: FeedbackAnalysis, user: CurrentUser, service: ReviewServiceDep
) -> ReviewAnswer:
    """A manager sends the right points for a feedback that the AI could not read."""
    status = await service.approve(user, feedback_id, corrected)
    return ReviewAnswer(feedback_id=feedback_id, status=status)
