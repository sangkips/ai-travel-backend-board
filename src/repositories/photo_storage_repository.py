"""Object storage for Photo files (Cloudflare R2, or any S3-compatible server locally).

Keys are derived from the Photo's id. An upload lands in the private incoming
bucket; the cleaned image and its thumbnail go to the public bucket only once
the Photo is Approved, so nothing public ever carries the original's EXIF.
boto3 is synchronous, so calls run in a thread.
"""

import asyncio
import uuid
from functools import cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from src.settings import settings

UPLOAD_URL_LIFETIME_SECONDS = 15 * 60


@cache
def _client():
    return boto3.client(
        "s3",
        endpoint_url=settings.STORAGE_ENDPOINT_URL,
        aws_access_key_id=settings.STORAGE_ACCESS_KEY_ID,
        aws_secret_access_key=settings.STORAGE_SECRET_ACCESS_KEY,
        region_name="auto",  # what R2 expects
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            # boto3 1.36+ adds checksums to every request by default; S3-compatible stores
            # such as R2 may not support them all, so send them only where the S3 API requires.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


def _incoming_key(photo_id: uuid.UUID) -> str:
    return f"incoming/{photo_id}"


def _full_key(photo_id: uuid.UUID) -> str:
    return f"photos/{photo_id}"


def _thumbnail_key(photo_id: uuid.UUID) -> str:
    return f"thumbnails/{photo_id}"


class PhotoStorageRepository:
    """Reads and writes Photo files in object storage."""

    def __init__(self, client=None) -> None:
        self._s3 = client or _client()

    def upload_url(self, photo_id: uuid.UUID, content_type: str) -> str:
        """A presigned PUT URL for the original; the upload must send this Content-Type."""
        return self._s3.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": settings.PHOTO_INCOMING_BUCKET,
                "Key": _incoming_key(photo_id),
                "ContentType": content_type,
            },
            ExpiresIn=UPLOAD_URL_LIFETIME_SECONDS,
        )

    async def upload_size(self, photo_id: uuid.UUID) -> int | None:
        """Size in bytes of the uploaded original, or None if nothing was uploaded."""

        def head() -> int | None:
            try:
                obj = self._s3.head_object(Bucket=settings.PHOTO_INCOMING_BUCKET, Key=_incoming_key(photo_id))
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                    return None
                raise
            return obj["ContentLength"]

        return await asyncio.to_thread(head)

    async def read_upload(self, photo_id: uuid.UUID, max_bytes: int) -> bytes:
        """The original the reviewer uploaded, cut off after ``max_bytes + 1`` bytes.

        The upload URL stays valid after confirming, so the object may have
        been replaced by a bigger one: never read more than the caller allows.
        """

        def read() -> bytes:
            obj = self._s3.get_object(
                Bucket=settings.PHOTO_INCOMING_BUCKET, Key=_incoming_key(photo_id), Range=f"bytes=0-{max_bytes}"
            )
            return obj["Body"].read()

        return await asyncio.to_thread(read)

    async def delete_upload(self, photo_id: uuid.UUID) -> None:
        """Remove the original (it still carries its EXIF)."""
        await asyncio.to_thread(
            self._s3.delete_object, Bucket=settings.PHOTO_INCOMING_BUCKET, Key=_incoming_key(photo_id)
        )

    async def delete_uploads(self, photo_ids: list[uuid.UUID]) -> None:
        """Remove any originals uploaded for these Photos, in batches of the 1000 keys S3 allows per call."""
        keys = [{"Key": _incoming_key(photo_id)} for photo_id in photo_ids]
        for start in range(0, len(keys), 1000):
            await asyncio.to_thread(
                self._s3.delete_objects,
                Bucket=settings.PHOTO_INCOMING_BUCKET,
                Delete={"Objects": keys[start : start + 1000], "Quiet": True},
            )

    async def publish(self, photo_id: uuid.UUID, full: bytes, thumbnail: bytes, content_type: str) -> None:
        """Put a cleaned Photo and its thumbnail in the public bucket."""
        for key, body in ((_full_key(photo_id), full), (_thumbnail_key(photo_id), thumbnail)):
            await asyncio.to_thread(
                self._s3.put_object,
                Bucket=settings.PHOTO_PUBLIC_BUCKET,
                Key=key,
                Body=body,
                ContentType=content_type,
            )


def public_url(photo_id: uuid.UUID) -> str:
    """Where anyone can fetch an Approved Photo."""
    return f"{settings.PHOTO_PUBLIC_BASE_URL.rstrip('/')}/{_full_key(photo_id)}"


def thumbnail_url(photo_id: uuid.UUID) -> str:
    """Where anyone can fetch an Approved Photo's thumbnail."""
    return f"{settings.PHOTO_PUBLIC_BASE_URL.rstrip('/')}/{_thumbnail_key(photo_id)}"
