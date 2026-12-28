"""Reads the upload form without trusting its size.

FastAPI can do this by itself, but then it reads the whole request before our code runs. Someone
without a tablet could fill the disk with one huge file. Here the route checks the tablet first,
and we stop reading as soon as it is too much.
"""

from fastapi import Request
from pydantic import ValidationError
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect
from starlette.types import Message

from app.core.errors import BadInput, FileTooBig
from app.modules.feedback.schemas import UploadFields

# Room for the two small fields and the lines between the parts of the form.
FORM_EXTRA_BYTES = 10_000


async def read_upload(request: Request, max_file_bytes: int) -> tuple[UploadFields, bytes]:
    received = 0

    async def count_and_receive() -> Message:
        nonlocal received
        message = await request.receive()
        received += len(message.get("body", b""))
        if received > max_file_bytes + FORM_EXTRA_BYTES:
            raise FileTooBig("file_too_big")
        return message

    try:
        async with Request(request.scope, count_and_receive).form(
            max_files=1, max_fields=2
        ) as form:
            audio = form.get("audio")
            fields = UploadFields.model_validate(
                {name: value for name, value in form.items() if name != "audio"}
            )
            content = await audio.read() if isinstance(audio, UploadFile) else None
    except (HTTPException, ValidationError) as error:
        raise BadInput("bad_input") from error
    except ClientDisconnect as error:
        # The Wi-Fi dropped in the middle. Normal in a restaurant, the tablet sends it again.
        raise BadInput("upload_stopped") from error

    if content is None:
        raise BadInput("audio_missing")
    if len(content) > max_file_bytes:
        raise FileTooBig("file_too_big")
    return fields, content
