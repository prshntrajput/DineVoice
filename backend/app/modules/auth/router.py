from uuid import UUID

from fastapi import APIRouter, Request, Response

from app.core.api import ErrorAnswer
from app.core.cookies import SESSION_COOKIE, delete_secret_cookie, set_secret_cookie
from app.dependencies import (
    AuthServiceDep,
    ClientIp,
    CurrentOwner,
    CurrentUser,
    ManagerServiceDep,
)
from app.modules.auth.schemas import LoginInput, Manager, Me, NewManager, PasswordChange
from app.modules.auth.service import LOGIN_LASTS

router = APIRouter(prefix="/auth", tags=["login"])
managers_router = APIRouter(prefix="/managers", tags=["managers"])


@router.post(
    "/login", responses={status: {"model": ErrorAnswer} for status in (401, 403, 422, 429, 503)}
)
async def login(body: LoginInput, response: Response, ip: ClientIp, auth: AuthServiceDep) -> Me:
    user, token = await auth.login(body.email, body.password.get_secret_value(), ip)
    set_secret_cookie(response, SESSION_COOKIE, token, LOGIN_LASTS)
    return await auth.describe(user)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, auth: AuthServiceDep) -> None:
    """The row is deleted. So a copy of the cookie is useless too."""
    await auth.logout(request.cookies.get(SESSION_COOKIE))
    delete_secret_cookie(response, SESSION_COOKIE)


@router.get("/me", responses={401: {"model": ErrorAnswer}})
async def me(user: CurrentUser, auth: AuthServiceDep) -> Me:
    return await auth.describe(user)


@router.post(
    "/password",
    status_code=204,
    responses={status: {"model": ErrorAnswer} for status in (401, 403, 422, 429, 503)},
)
async def change_password(
    body: PasswordChange,
    request: Request,
    ip: ClientIp,
    user: CurrentUser,
    auth: AuthServiceDep,
) -> None:
    await auth.change_password(
        user,
        request.cookies[SESSION_COOKIE],
        body.old_password.get_secret_value(),
        body.new_password.get_secret_value(),
        ip,
    )


@managers_router.get("", responses={status: {"model": ErrorAnswer} for status in (401, 403)})
async def list_managers(owner: CurrentOwner, managers: ManagerServiceDep) -> list[Manager]:
    return await managers.list(owner.restaurant_id)


@managers_router.post(
    "",
    status_code=201,
    responses={status: {"model": ErrorAnswer} for status in (401, 403, 409, 422)},
)
async def add_manager(
    body: NewManager, owner: CurrentOwner, managers: ManagerServiceDep
) -> Manager:
    return await managers.add(owner.restaurant_id, body.email, body.password.get_secret_value())


@managers_router.delete(
    "/{user_id}",
    status_code=204,
    responses={status: {"model": ErrorAnswer} for status in (401, 403, 404, 422)},
)
async def remove_manager(user_id: UUID, owner: CurrentOwner, managers: ManagerServiceDep) -> None:
    await managers.remove(owner.restaurant_id, user_id)
