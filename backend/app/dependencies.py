"""What a route can ask for. FastAPI makes it and gives it to the route."""

from typing import Annotated, cast

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie

from app.core.config import Settings, get_settings
from app.core.cookies import DEVICE_COOKIE, SESSION_COOKIE
from app.core.db import Database
from app.core.errors import NotAllowed
from app.core.logs import add_to_log_context
from app.core.rate_limit import RateLimiter
from app.modules.assistant.service import Assistant
from app.modules.auth.managers import ManagerService
from app.modules.auth.service import AuthService, KnownUser
from app.modules.devices.service import DeviceService, KnownDevice
from app.modules.feedback.reading import FeedbackReader
from app.modules.feedback.removal import FeedbackRemover
from app.modules.feedback.review import ReviewService
from app.modules.feedback.service import FeedbackService
from app.modules.usage.budget import DailyBudget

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


def get_client_ip(request: Request) -> str:
    """Uvicorn puts the real one here, if the request comes from a proxy that it trusts."""
    return request.client.host if request.client else "unknown"


def get_device_service(request: Request) -> DeviceService:
    return cast(DeviceService, request.app.state.devices)


DeviceServiceDep = Annotated[DeviceService, Depends(get_device_service)]


def get_limiter(request: Request) -> RateLimiter:
    return cast(RateLimiter, request.app.state.limiter)


LimiterDep = Annotated[RateLimiter, Depends(get_limiter)]


async def get_current_device(
    devices: DeviceServiceDep, token: Annotated[str | None, Depends(device_cookie)]
) -> KnownDevice:
    device = await devices.recognize(token)
    add_to_log_context(restaurant_id=device.restaurant_id, device_id=device.id)
    return device


CurrentDevice = Annotated[KnownDevice, Depends(get_current_device)]


async def get_uploading_device(device: CurrentDevice, limiter: LimiterDep) -> KnownDevice:
    """Counted by tablet and not by IP, because all tablets of a restaurant share one Wi-Fi."""
    await limiter.count_if_possible(
        ("10/minute", "upload", device.id),
        ("300/day", "upload", device.id),
        ("1000/day", "uploads_of_restaurant", device.restaurant_id),
    )
    return device


def get_review_service(request: Request) -> ReviewService:
    return cast(ReviewService, request.app.state.reviews)


def get_auth_service(request: Request) -> AuthService:
    return cast(AuthService, request.app.state.auth)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


async def get_current_user(
    auth: AuthServiceDep,
    limiter: LimiterDep,
    token: Annotated[str | None, Depends(session_cookie)],
) -> KnownUser:
    """Every route for logged-in people uses this, so they all share one limit."""
    user = await auth.recognize(token)
    add_to_log_context(restaurant_id=user.restaurant_id, user_id=user.id)
    await limiter.count_if_possible(("120/minute", "user", user.id))
    return user


def get_manager_service(request: Request) -> ManagerService:
    return cast(ManagerService, request.app.state.managers)


def get_feedback_reader(request: Request) -> FeedbackReader:
    return cast(FeedbackReader, request.app.state.reader)


def get_feedback_remover(request: Request) -> FeedbackRemover:
    return cast(FeedbackRemover, request.app.state.remover)


FeedbackRemoverDep = Annotated[FeedbackRemover, Depends(get_feedback_remover)]


def get_assistant(request: Request) -> Assistant:
    return cast(Assistant, request.app.state.assistant)


def get_database(request: Request) -> Database:
    return cast(Database, request.app.state.database)


def get_budget(request: Request) -> DailyBudget:
    return cast(DailyBudget, request.app.state.budget)


BudgetDep = Annotated[DailyBudget, Depends(get_budget)]
FeedbackReaderDep = Annotated[FeedbackReader, Depends(get_feedback_reader)]
DatabaseDep = Annotated[Database, Depends(get_database)]
AssistantDep = Annotated[Assistant, Depends(get_assistant)]
FeedbackServiceDep = Annotated[FeedbackService, Depends(get_feedback_service)]
ReviewServiceDep = Annotated[ReviewService, Depends(get_review_service)]
ManagerServiceDep = Annotated[ManagerService, Depends(get_manager_service)]
ClientIp = Annotated[str, Depends(get_client_ip)]
CurrentUser = Annotated[KnownUser, Depends(get_current_user)]


def get_current_owner(user: CurrentUser) -> KnownUser:
    """Hiding a button in the web app is not security. This is."""
    if user.role != "owner":
        raise NotAllowed("only_owner")
    return user


CurrentOwner = Annotated[KnownUser, Depends(get_current_owner)]
UploadingDevice = Annotated[KnownDevice, Depends(get_uploading_device)]
