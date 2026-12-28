from uuid import UUID

from fastapi import APIRouter, Request, Response

from app.core.api import ErrorAnswer
from app.core.cookies import (
    DEVICE_COOKIE,
    SESSION_COOKIE,
    delete_secret_cookie,
    set_secret_cookie,
)
from app.dependencies import (
    AuthServiceDep,
    ClientIp,
    CurrentDevice,
    CurrentOwner,
    DeviceServiceDep,
)
from app.modules.devices.schemas import NewTablet, PairCode, PairInput, Tablet, ThisTablet
from app.modules.devices.service import PAIRING_LASTS

router = APIRouter(prefix="/devices", tags=["tablets"])


@router.get("", responses={status: {"model": ErrorAnswer} for status in (401, 403)})
async def list_tablets(owner: CurrentOwner, devices: DeviceServiceDep) -> list[Tablet]:
    return await devices.list(owner.restaurant_id)


@router.post(
    "", status_code=201, responses={status: {"model": ErrorAnswer} for status in (401, 403, 422)}
)
async def add_tablet(body: NewTablet, owner: CurrentOwner, devices: DeviceServiceDep) -> PairCode:
    """The code is shown only here, one time."""
    return await devices.add(owner.restaurant_id, body.name)


@router.delete(
    "/{device_id}",
    status_code=204,
    responses={status: {"model": ErrorAnswer} for status in (401, 403, 404, 422)},
)
async def remove_tablet(device_id: UUID, owner: CurrentOwner, devices: DeviceServiceDep) -> None:
    await devices.remove(owner.restaurant_id, device_id)


@router.post("/pair", responses={status: {"model": ErrorAnswer} for status in (403, 422, 429, 503)})
async def pair_tablet(
    body: PairInput,
    request: Request,
    response: Response,
    ip: ClientIp,
    devices: DeviceServiceDep,
    auth: AuthServiceDep,
) -> ThisTablet:
    """The code is the permission. The staff who type it have no account."""
    device, token = await devices.pair(body.code, ip)
    set_secret_cookie(response, DEVICE_COOKIE, token, PAIRING_LASTS)
    # Customers will hold this tablet. So a login that is open on it ends now.
    await auth.logout(request.cookies.get(SESSION_COOKIE))
    delete_secret_cookie(response, SESSION_COOKIE)
    return await devices.describe(device)


@router.get("/me", responses={401: {"model": ErrorAnswer}})
async def this_tablet(
    request: Request, response: Response, device: CurrentDevice, devices: DeviceServiceDep
) -> ThisTablet:
    """The recording screen asks this first. It also keeps the cookie alive."""
    set_secret_cookie(response, DEVICE_COOKIE, request.cookies[DEVICE_COOKIE], PAIRING_LASTS)
    return await devices.describe(device)
