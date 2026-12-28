from typing import Any

from fastapi import APIRouter, Request

from app.core.api import ErrorAnswer
from app.dependencies import CurrentDevice, FeedbackServiceDep, SettingsDep
from app.modules.feedback.schemas import UploadAnswer, UploadFields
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
    responses={status: {"model": ErrorAnswer} for status in (401, 413, 415, 422, 503)},
)
async def upload_feedback(
    request: Request,
    device: CurrentDevice,
    service: FeedbackServiceDep,
    settings: SettingsDep,
) -> UploadAnswer:
    """202 means: your recording is safe with us, and we work on it later."""
    fields, audio = await read_upload(request, settings.max_upload_bytes)
    feedback_id = await service.save_recording(
        device, fields.client_submission_id, fields.consent_version, audio
    )
    return UploadAnswer(feedback_id=feedback_id)
