"""What a route can ask for. FastAPI makes it and gives it to the route."""

from typing import Annotated, cast

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie

from app.core.config import Settings, get_settings
from app.modules.auth.service import AuthService, KnownUser
from app.modules.devices.service import DeviceService, KnownDevice
from app.modules.feedback.review import ReviewService
from app.modules.feedback.service import FeedbackService

DEVICE_COOKIE = "dinevoice_device"
device_cookie = APIKeyCookie(name=DEVICE_COOKIE, scheme_name="Tablet", auto_error=False)
SESSION_COOKIE = "dinevoice_session"
session_cookie = APIKeyCookie(name=SESSION_COOKIE, scheme_name="User", auto_error=False)

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_feedback_service(request: Request) -> FeedbackService:
    return cast(FeedbackService, request.app.state.feedback)


async def get_current_device(
    request: Request, token: Annotated[str | None, Depends(device_cookie)]
) -> KnownDevice:
    devices = cast(DeviceService, request.app.state.devices)
    return await devices.recognize(token)


def get_review_service(request: Request) -> ReviewService:
    return cast(ReviewService, request.app.state.reviews)


async def get_current_user(
    request: Request, token: Annotated[str | None, Depends(session_cookie)]
) -> KnownUser:
    auth = cast(AuthService, request.app.state.auth)
    return await auth.recognize(token)


FeedbackServiceDep = Annotated[FeedbackService, Depends(get_feedback_service)]
ReviewServiceDep = Annotated[ReviewService, Depends(get_review_service)]
CurrentUser = Annotated[KnownUser, Depends(get_current_user)]
CurrentDevice = Annotated[KnownDevice, Depends(get_current_device)]
