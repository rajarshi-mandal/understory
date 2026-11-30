from __future__ import annotations

import hashlib
import io
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_EDGE_PX = 2048
MAX_UPLOAD_BYTES = 40 * 1024 * 1024
MAX_PIXELS = 120_000_000
JPEG_QUALITY = 90
JPEG_FORMATS = {"JPEG", "MPO"}


class InvalidPhoto(ValueError):
    pass


@dataclass(frozen=True)
class StoredPhoto:
    id: str
    filename: str
    width: int
    height: int
    original_width: int
    original_height: int
    bytes: int
    sha256: str
    downscaled: bool


class PhotoStore:
    def __init__(self, directory: Path):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def path(self, photo_id: str) -> Path:
        return self.directory / f"{photo_id}.jpg"

    def save_jpeg(self, photo_id: str, data: bytes) -> StoredPhoto:
        if not data:
            raise InvalidPhoto("empty body; send the JPEG bytes")
        if len(data) > MAX_UPLOAD_BYTES:
            raise InvalidPhoto(f"photo is {len(data)} bytes; the limit is {MAX_UPLOAD_BYTES}")
        try:
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in JPEG_FORMATS:
                    raise InvalidPhoto(f"expected a JPEG, got {image.format or 'unknown format'}")
                width, height = image.size
                if width * height > MAX_PIXELS:
                    raise InvalidPhoto(f"{width}x{height} pixels is too large")
                if max(width, height) <= MAX_EDGE_PX:
                    image.verify()
                    stored, downscaled = data, False
                else:
                    stored, downscaled = self._downscale(image), True
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as error:
            raise InvalidPhoto(f"not a readable JPEG: {error}") from error

        with Image.open(io.BytesIO(stored)) as check:
            out_width, out_height = check.size
        self._atomic_write(self.path(photo_id), stored)
        return StoredPhoto(
            id=photo_id,
            filename=self.path(photo_id).name,
            width=out_width,
            height=out_height,
            original_width=width,
            original_height=height,
            bytes=len(stored),
            sha256=hashlib.sha256(stored).hexdigest(),
            downscaled=downscaled,
        )

    @staticmethod
    def _downscale(image: Image.Image) -> bytes:
        icc_profile = image.info.get("icc_profile")
        upright = ImageOps.exif_transpose(image)
        upright.thumbnail((MAX_EDGE_PX, MAX_EDGE_PX), Image.Resampling.LANCZOS)
        if upright.mode not in ("RGB", "L"):
            upright = upright.convert("RGB")
        buffer = io.BytesIO()
        options = {"quality": JPEG_QUALITY, "optimize": True}
        if icc_profile:
            options["icc_profile"] = icc_profile
        upright.save(buffer, format="JPEG", **options)
        return buffer.getvalue()

    def _atomic_write(self, path: Path, data: bytes) -> None:
        handle, temp = tempfile.mkstemp(dir=self.directory, prefix=".upload-", suffix=".jpg")
        try:
            with os.fdopen(handle, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(temp, 0o644)
            os.replace(temp, path)
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise
