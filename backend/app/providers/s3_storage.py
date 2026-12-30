"""Keeps the audio files. Works with every storage that speaks S3: AWS, Cloudflare R2, SeaweedFS."""

import asyncio
from datetime import timedelta
from typing import Any

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]

from app.core.config import Settings
from app.core.errors import PermanentProviderError, TemporaryProviderError


def create_s3_client(settings: Settings) -> Any:  # noqa: ANN401 - boto3 builds its classes at run time
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_url,
        aws_access_key_id=settings.s3_access_key.get_secret_value(),
        aws_secret_access_key=settings.s3_secret_key.get_secret_value(),
        region_name=settings.s3_region,
        config=Config(
            signature_version="s3v4",  # the older one makes links that some storages refuse
            # The bucket goes into the path and not in front of the address. So all links start
            # with S3_URL, and the web app can allow exactly this one address.
            s3={"addressing_style": "path"},
            connect_timeout=5,
            read_timeout=20,
            retries={"mode": "standard", "total_max_attempts": 3},
            # Newer checksums that only AWS itself understands for sure.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


class S3Storage:
    def __init__(self, client: Any, bucket: str) -> None:  # noqa: ANN401
        self._client = client
        self._bucket = bucket

    async def save(self, key: str, content: bytes, content_type: str) -> None:
        try:
            # boto3 blocks while it waits, so it runs in a thread and the API can go on.
            await asyncio.to_thread(
                self._client.put_object,
                Bucket=self._bucket,
                Key=key,
                Body=content,
                ContentType=content_type,
            )
        except (BotoCoreError, ClientError) as error:
            raise TemporaryProviderError("storage_unavailable") from error

    async def load(self, key: str) -> bytes:
        try:
            return await asyncio.to_thread(self._read, key)
        except ClientError as error:
            if error.response["Error"]["Code"] == "NoSuchKey":
                raise PermanentProviderError("audio_missing") from error
            raise TemporaryProviderError("storage_unavailable") from error
        except BotoCoreError as error:
            raise TemporaryProviderError("storage_unavailable") from error

    async def delete(self, key: str) -> None:
        try:
            await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=key)
        except (BotoCoreError, ClientError) as error:
            raise TemporaryProviderError("storage_unavailable") from error

    async def link(self, key: str, works_for: timedelta) -> str:
        """This only signs the address. Nothing is sent, so it can't wait or fail."""
        url: str = self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": key},
            ExpiresIn=int(works_for.total_seconds()),
        )
        return url

    def _read(self, key: str) -> bytes:
        content: bytes = self._client.get_object(Bucket=self._bucket, Key=key)["Body"].read()
        return content
