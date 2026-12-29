"""Our two cookies: one for a logged-in user, one for a tablet. Both hold only a secret token."""

from datetime import timedelta

from fastapi import Response

SESSION_COOKIE = "dinevoice_session"
DEVICE_COOKIE = "dinevoice_device"


def set_secret_cookie(response: Response, name: str, token: str, lasts: timedelta) -> None:
    response.set_cookie(
        name,
        token,
        max_age=int(lasts.total_seconds()),
        httponly=True,  # JavaScript can't read it
        secure=True,  # only over HTTPS. Chrome also accepts http://localhost, Safari does not
        samesite="lax",  # other websites can't send it along with their forms
    )


def delete_secret_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, httponly=True, secure=True, samesite="lax")
