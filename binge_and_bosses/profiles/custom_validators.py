from io import BytesIO
from django import forms
from django.core.files.uploadedfile import InMemoryUploadedFile
from PIL import Image, ImageOps, UnidentifiedImageError
from math import pow

MAX_AVATAR_MB = 2
MAX_AVATAR_BYTES = MAX_AVATAR_MB * (int(pow(1024, 2)))
ALLOWED_FORMATS = ("JPEG", "PNG", "GIF", "WEBP")
MAX_SIDE = 2048  # Reject anything larger before decoding it
OUTPUT_SIDE = 512  # Stored avatars are shrunk to fit this


def clean_avatar_upload(upload):
    """
    Validate an uploaded avatar and return freshly re-encoded
    PNG.

    Only decoded pixels are saved, nothing appended to the file and any
    metadata is discarded
    """
    if upload.size > MAX_AVATAR_BYTES:
        raise forms.ValidationError(f"Image must be smaller than {MAX_AVATAR_MB} MB")

    try:
        upload.seek(0)
        img = Image.open(upload, formats=ALLOWED_FORMATS)

    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise forms.ValidationError("Use a valid JPEG, PNG, GIF, or WEBP image")

    if img.format not in ALLOWED_FORMATS:
        raise forms.ValidationError("Use a valid JPEG, PNG, GIF, or WEBP image")

    if max(img.size) > MAX_SIDE:
        raise forms.ValidationError(f"Image must be at most {MAX_SIDE}px on each side")

    out = BytesIO()
    # Decode + Re-Encode
    try:
        img = ImageOps.exif_transpose(img)
        img.thumbnail((OUTPUT_SIDE, OUTPUT_SIDE))
        has_alpha = img.mode in ("RGBA", "LA") or "transparency" in img.info
        img = img.convert("RGBA" if has_alpha else "RGB")
        img.save(out, format="PNG", optimize=True)

    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise forms.ValidationError("That image is corrupt or cannot be processed")

    size = out.tell()
    out.seek(0)
    return InMemoryUploadedFile(out, "avatar", "avatar.png", "image/png", size, None)
