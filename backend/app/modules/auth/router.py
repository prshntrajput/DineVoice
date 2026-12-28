from fastapi import APIRouter, Request, Response

from app.core.api import ErrorAnswer
from app.core.cookies import SESSION_COOKIE, delete_secret_cookie, set_secret_cookie
from app.dependencies import AuthServiceDep, CurrentUser
from app.modules.auth.schemas import LoginInput, Me, PasswordChange
from app.modules.auth.service import LOGIN_LASTS

router = APIRouter(prefix="/auth", tags=["login"])


def ip_of(request: Request) -> str:
    """Uvicorn puts the real one here, if the request comes from a proxy that it trusts."""
    return request.client.host if request.client else "unknown"


@router.post(
    "/login", responses={status: {"model": ErrorAnswer} for status in (401, 403, 422, 429, 503)}
)
async def login(body: LoginInput, request: Request, response: Response, auth: AuthServiceDep) -> Me:
    user, token = await auth.login(body.email, body.password.get_secret_value(), ip_of(request))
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
    body: PasswordChange, request: Request, user: CurrentUser, auth: AuthServiceDep
) -> None:
    await auth.change_password(
        user,
        request.cookies[SESSION_COOKIE],
        body.old_password.get_secret_value(),
        body.new_password.get_secret_value(),
        ip_of(request),
    )
