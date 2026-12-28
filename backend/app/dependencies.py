"""What a route can ask for. FastAPI makes it and gives it to the route."""

from typing import Annotated, cast

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie

from app.core.config import Settings, get_settings
from app.core.cookies import DEVICE_COOKIE, SESSION_COOKIE
from app.core.errors import NotAllowed
from app.modules.auth.service import AuthService, KnownUser
from app.modules.devices.service import DeviceService, KnownDevice
from app.modules.feedback.review import ReviewService
from app.modules.feedback.service import FeedbackService

device_cookie = APIKeyCookie(name=DEVICE_COOKIE, scheme_name="Tablet", auto_error=False)
session_cookie = APIKeyCookie(name=SESSION_COOKIE, scheme_name="User", auto_error=False)

SettingsDep = Annotated[Settings, Depends(get_settings)]


def check_origin(request: Request, settings: SettingsDep) -> None:
    """Another website could make a logged-in browser send a request to us (CSRF).

    The browser writes in "Origin" where a request comes from, and no website can change or
    remove that. A program without a browser sends no Origin, and it has no cookies to steal.
    """
    origin = request.headers.get("origin")
    changes_something = request.method not in ("GET", "HEAD", "OPTIONS")
    if changes_something and origin is not None and origin != settings.web_origin:
        raise NotAllowed("wrong_origin")


def get_feedback_service(request: Request) -> FeedbackService:
    return cast(FeedbackService, request.app.state.feedback)


async def get_current_device(
    request: Request, token: Annotated[str | None, Depends(device_cookie)]
) -> KnownDevice:
    devices = cast(DeviceService, request.app.state.devices)
    return await devices.recognize(token)


def get_review_service(request: Request) -> ReviewService:
    return cast(ReviewService, request.app.state.reviews)


def get_auth_service(request: Request) -> AuthService:
    return cast(AuthService, request.app.state.auth)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


async def get_current_user(
    auth: AuthServiceDep, token: Annotated[str | None, Depends(session_cookie)]
) -> KnownUser:
    return await auth.recognize(token)


FeedbackServiceDep = Annotated[FeedbackService, Depends(get_feedback_service)]
ReviewServiceDep = Annotated[ReviewService, Depends(get_review_service)]
CurrentUser = Annotated[KnownUser, Depends(get_current_user)]
CurrentDevice = Annotated[KnownDevice, Depends(get_current_device)]
