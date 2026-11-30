from __future__ import annotations

import io
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pillow_heif
from PIL import Image, ImageOps

from .capture import sharpness
from .exif import PhotoMeta, read_meta

pillow_heif.register_heif_opener()

SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".heic", ".heif"})
MODEL_SHORT_SIDE, MODEL_QUALITY = 320, 93
THUMB_LONG_EDGE, THUMB_QUALITY = 480, 82
DISPLAY_LONG_EDGE, DISPLAY_QUALITY = 2048, 90
MAX_PIXELS = 120_000_000


class UnreadablePhoto(ValueError):
    pass


@dataclass(frozen=True)
class Decoded:
    meta: PhotoMeta
    format: str
    sharpness: float


def is_photo(path: Path) -> bool:
    return path.suffix.lower() in SUFFIXES and not path.name.startswith(".")


def _open_upright(source: Path) -> tuple[Image.Image, PhotoMeta, str, bytes | None]:
    try:
        with Image.open(source) as image:
            if image.width * image.height > MAX_PIXELS:
                raise UnreadablePhoto(f"{image.width}x{image.height} pixels is too large")
            meta = read_meta(image)
            fmt = image.format or source.suffix.lstrip(".").upper()
            icc = image.info.get("icc_profile")
            upright = ImageOps.exif_transpose(image)
            rgb = upright.convert("RGB")
    except UnreadablePhoto:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise UnreadablePhoto(f"not a readable photo: {error}") from error
    return rgb, meta, fmt, icc


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=path.suffix)
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(data)
        os.chmod(temp, 0o644)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def _jpeg(image: Image.Image, quality: int, icc: bytes | None = None) -> bytes:
    buffer = io.BytesIO()
    options: dict[str, object] = {"quality": quality, "optimize": True}
    if icc:
        options["icc_profile"] = icc
    image.save(buffer, format="JPEG", **options)
    return buffer.getvalue()


def model_input(rgb: Image.Image) -> Image.Image:
    scale = MODEL_SHORT_SIDE / min(rgb.size)
    if scale >= 1:
        return rgb
    return rgb.resize((round(rgb.width * scale), round(rgb.height * scale)), Image.Resampling.BICUBIC)


def decode(source: Path, thumb_path: Path, model_path: Path) -> Decoded:
    rgb, meta, fmt, icc = _open_upright(source)
    atomic_write(model_path, _jpeg(model_input(rgb), MODEL_QUALITY))
    thumb = rgb.copy()
    thumb.thumbnail((THUMB_LONG_EDGE, THUMB_LONG_EDGE), Image.Resampling.LANCZOS, reducing_gap=3.0)
    atomic_write(thumb_path, _jpeg(thumb, THUMB_QUALITY, icc))
    return Decoded(meta=meta, format=fmt, sharpness=sharpness(rgb))


def measure_sharpness(source: Path) -> float:
    rgb, _, _, _ = _open_upright(source)
    return sharpness(rgb)


def display_jpeg(source: Path) -> bytes:
    rgb, _, _, icc = _open_upright(source)
    rgb.thumbnail((DISPLAY_LONG_EDGE, DISPLAY_LONG_EDGE), Image.Resampling.LANCZOS, reducing_gap=3.0)
    return _jpeg(rgb, DISPLAY_QUALITY, icc)
