"""What a route can ask for. FastAPI makes it and gives it to the route."""

from typing import Annotated, cast

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie

from app.core.config import Settings, get_settings
from app.modules.devices.service import DeviceService, KnownDevice
from app.modules.feedback.service import FeedbackService

DEVICE_COOKIE = "dinevoice_device"
device_cookie = APIKeyCookie(name=DEVICE_COOKIE, auto_error=False)

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_feedback_service(request: Request) -> FeedbackService:
    return cast(FeedbackService, request.app.state.feedback)


async def get_current_device(
    request: Request, token: Annotated[str | None, Depends(device_cookie)]
) -> KnownDevice:
    devices = cast(DeviceService, request.app.state.devices)
    return await devices.recognize(token)


FeedbackServiceDep = Annotated[FeedbackService, Depends(get_feedback_service)]
CurrentDevice = Annotated[KnownDevice, Depends(get_current_device)]
