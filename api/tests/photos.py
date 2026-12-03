"""Helpers for Photo tests: real image bytes and the upload flow over GraphQL."""

import io

import httpx
from PIL import ExifTags, Image

from tests.gql import data


def jpeg_with_location(width: int = 1600, height: int = 1200, orientation: int | None = None) -> bytes:
    """A JPEG carrying the GPS position and camera details a phone would embed (and its Orientation tag, if given)."""
    exif = Image.Exif()
    exif[ExifTags.Base.Make] = "PhoneCam"
    if orientation is not None:
        exif[ExifTags.Base.Orientation] = orientation
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    gps[ExifTags.GPS.GPSLatitudeRef] = "S"
    gps[ExifTags.GPS.GPSLatitude] = (1.0, 30.0, 0.0)
    gps[ExifTags.GPS.GPSLongitudeRef] = "E"
    gps[ExifTags.GPS.GPSLongitude] = (35.0, 8.0, 0.0)
    out = io.BytesIO()
    Image.new("RGB", (width, height), (40, 120, 60)).save(out, "JPEG", exif=exif)
    return out.getvalue()


def exif_of(image: bytes) -> Image.Exif:
    """The EXIF block of an image (empty if it has none)."""
    return Image.open(io.BytesIO(image)).getexif()


def size_of(image: bytes) -> tuple[int, int]:
    """Width and height of an image."""
    return Image.open(io.BytesIO(image)).size


async def upload_photo(
    client: httpx.AsyncClient, token: str, review_id: str, image: bytes, content_type: str = "image/jpeg"
) -> dict:
    """Request an upload, PUT the bytes to storage like a phone would, and confirm it; return the Photo."""
    d = await data(
        client,
        f'mutation {{ requestPhotoUpload(reviewId: "{review_id}", contentType: "{content_type}")'
        " { photoId uploadUrl } }",
        token=token,
    )
    upload = d["requestPhotoUpload"]
    async with httpx.AsyncClient() as storage:
        put = await storage.put(upload["uploadUrl"], content=image, headers={"Content-Type": content_type})
    assert put.status_code == 200, put.text
    d = await data(
        client,
        f'mutation {{ confirmPhotoUpload(photoId: "{upload["photoId"]}")'
        " { id url moderationStatus moderationReason } }",
        token=token,
    )
    return d["confirmPhotoUpload"]
