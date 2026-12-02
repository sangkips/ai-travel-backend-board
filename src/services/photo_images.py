"""Image cleaning for Photos: drop EXIF (GPS position, camera details) and make a thumbnail."""

import io
from dataclasses import dataclass

from PIL import Image, ImageOps

THUMBNAIL_MAX_SIDE = 400
# Lossy re-encodes keep this quality (Pillow's default, 75, visibly softens photos).
PUBLISHED_QUALITY = 90
# The Automated Check sees a JPEG copy this size: plenty to judge, and well inside provider request limits.
CHECK_COPY_MAX_SIDE = 1536
# Pillow format name → the Content-Type it is served with.
ACCEPTED_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


# Larger images are refused before decoding: a few kilobytes of PNG can claim billions of pixels.
MAX_MEGAPIXELS = 60
TOO_MANY_PIXELS = f"Photos can be at most {MAX_MEGAPIXELS} megapixels"
UNREADABLE = "Not a readable JPEG, PNG or WebP image"


class UnusableImageError(ValueError):
    """The upload can't become a Photo; ``reason`` is shown to its author."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class CleanedPhoto:
    """A Photo's publishable files, both in ``content_type``, and a small JPEG copy for the Automated Check."""

    full: bytes
    thumbnail: bytes
    content_type: str
    for_check: bytes


def clean(original: bytes) -> CleanedPhoto:
    """Re-encode ``original`` upright, opaque and without metadata, plus a thumbnail and a copy for the check.

    Raises UnusableImageError (with the reason for the author) if it can't become a Photo.
    """
    try:
        with Image.open(io.BytesIO(original), formats=sorted(ACCEPTED_FORMATS)) as source:
            width, height = source.size
            if width * height > MAX_MEGAPIXELS * 1_000_000:
                raise UnusableImageError(TOO_MANY_PIXELS)
            # Multi-frame camera JPEGs open as "MPO"; the first frame is the photo.
            image_format = "JPEG" if source.format in (None, "MPO") else source.format
            # Re-drawing the pixels into a new image leaves every metadata block behind, except
            # the colour profile, which is kept: it says nothing about where or who.
            icc_profile = source.info.get("icc_profile")
            upright = ImageOps.exif_transpose(source)
            if upright.mode in ("P", "PA", "RGBA", "LA", "La", "RGBa") or "transparency" in source.info:
                # Published opaque, flattened onto white, so the Automated Check sees exactly what
                # viewers see: content hidden in the alpha channel can't slip past it.
                with_alpha = upright.convert("RGBA")
                bare = Image.new("RGB", upright.size, (255, 255, 255))
                bare.paste(with_alpha, mask=with_alpha.getchannel("A"))
            else:
                bare = Image.new(upright.mode, upright.size)
                bare.paste(upright)
    except Image.DecompressionBombError as exc:  # Pillow's own, larger limit, checked as it opens
        raise UnusableImageError(TOO_MANY_PIXELS) from exc
    except UnusableImageError:
        raise
    except (OSError, SyntaxError, ValueError) as exc:  # Pillow's ways of saying it can't decode the bytes
        raise UnusableImageError(UNREADABLE) from exc
    # Smaller copies are resized straight from ``bare``, never via a second full-size copy.
    thumbnail = _at_most(bare, THUMBNAIL_MAX_SIDE)
    for_check = _at_most(bare, CHECK_COPY_MAX_SIDE).convert("RGB")
    return CleanedPhoto(
        full=_encode(bare, image_format, icc_profile),
        thumbnail=_encode(thumbnail, image_format, icc_profile),
        content_type=ACCEPTED_FORMATS[image_format],
        for_check=_encode(for_check, "JPEG", None),
    )


def _at_most(image: Image.Image, max_side: int) -> Image.Image:
    """``image`` shrunk to fit ``max_side`` (never enlarged)."""
    if max(image.size) <= max_side:
        return image
    return ImageOps.contain(image, (max_side, max_side))


def _encode(image: Image.Image, image_format: str, icc_profile: bytes | None) -> bytes:
    options: dict = {"quality": PUBLISHED_QUALITY} if image_format in ("JPEG", "WEBP") else {}
    if icc_profile:
        options["icc_profile"] = icc_profile
    out = io.BytesIO()
    image.save(out, image_format, **options)
    return out.getvalue()
