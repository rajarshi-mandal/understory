from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from PIL import Image

LOCAL_TZ = ZoneInfo("America/New_York")

EXIF_IFD, GPS_IFD = 0x8769, 0x8825
ORIENTATION, MAKE, MODEL, SOFTWARE, DATETIME = 0x0112, 0x010F, 0x0110, 0x0131, 0x0132
DATETIME_ORIGINAL, OFFSET_TIME, OFFSET_TIME_ORIGINAL = 0x9003, 0x9010, 0x9011
SUBSEC_TIME, SUBSEC_TIME_ORIGINAL = 0x9290, 0x9291
EXPOSURE_TIME, F_NUMBER, ISO_SPEED, BRIGHTNESS = 0x829A, 0x829D, 0x8827, 0x9203
DIGITAL_ZOOM_RATIO, FOCAL_35MM = 0xA404, 0xA405
GPS_LAT_REF, GPS_LAT, GPS_LON_REF, GPS_LON, GPS_ALT_REF, GPS_ALT = 1, 2, 3, 4, 5, 6
GPS_IMG_DIRECTION, GPS_H_ERROR = 17, 31


@dataclass(frozen=True)
class PhotoMeta:
    taken_at: datetime | None
    tz_assumed: bool
    lat: float | None
    lon: float | None
    gps_accuracy_m: float | None
    heading_deg: float | None
    altitude_m: float | None
    orientation: int
    width: int
    height: int
    make: str | None
    model: str | None
    software: str | None
    exposure_time_s: float | None
    f_number: float | None
    iso: int | None
    brightness_ev: float | None
    focal35_mm: float | None = None
    digital_zoom_ratio: float | None = None

    @property
    def has_gps(self) -> bool:
        return self.lat is not None and self.lon is not None

    @property
    def ev100(self) -> float | None:
        if not (self.exposure_time_s and self.f_number and self.iso):
            return None
        return math.log2(self.f_number**2 / self.exposure_time_s) - math.log2(self.iso / 100)


def _number(value: object) -> float | None:
    if isinstance(value, tuple | list):
        value = value[0] if value else None
    try:
        number = float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return number if math.isfinite(number) else None


def _text(value: object) -> str | None:
    if isinstance(value, bytes):
        value = value.decode("ascii", "ignore")
    if not isinstance(value, str):
        return None
    value = value.strip("\x00 ").strip()
    return value or None


def _offset(text: str | None) -> timezone | None:
    if not text or len(text) < 6 or text[0] not in "+-":
        return None
    try:
        hours, minutes = int(text[1:3]), int(text[4:6])
    except ValueError:
        return None
    delta = timedelta(hours=hours, minutes=minutes)
    return timezone(delta if text[0] == "+" else -delta)


def _capture_time(stamp: str | None, subsec: str | None, offset: str | None) -> tuple[datetime | None, bool]:
    if not stamp:
        return None, False
    try:
        naive = datetime.strptime(stamp[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None, False
    if subsec and subsec.isdigit():
        naive = naive.replace(microsecond=int((subsec + "000000")[:6]))
    tz = _offset(offset)
    if tz is not None:
        return naive.replace(tzinfo=tz), False
    return naive.replace(tzinfo=LOCAL_TZ), True


def _degrees(dms: object, ref: object) -> float | None:
    if not isinstance(dms, tuple | list) or len(dms) != 3:
        return None
    parts = [_number(v) for v in dms]
    if any(p is None for p in parts):
        return None
    d, m, s = parts
    value = d + m / 60 + s / 3600
    return -value if _text(ref) in ("S", "W") else value


def read_meta(image: Image.Image) -> PhotoMeta:
    exif = image.getexif()
    sub = exif.get_ifd(EXIF_IFD)
    gps = exif.get_ifd(GPS_IFD)

    taken_at, assumed = _capture_time(_text(sub.get(DATETIME_ORIGINAL)), _text(sub.get(SUBSEC_TIME_ORIGINAL)),
                                      _text(sub.get(OFFSET_TIME_ORIGINAL)))
    if taken_at is None:
        taken_at, assumed = _capture_time(_text(exif.get(DATETIME)), _text(sub.get(SUBSEC_TIME)),
                                          _text(sub.get(OFFSET_TIME)))

    lat, lon = _degrees(gps.get(GPS_LAT), gps.get(GPS_LAT_REF)), _degrees(gps.get(GPS_LON), gps.get(GPS_LON_REF))
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        lat = lon = None
    altitude = _number(gps.get(GPS_ALT))
    if altitude is not None and gps.get(GPS_ALT_REF) in (1, b"\x01"):
        altitude = -altitude
    heading = _number(gps.get(GPS_IMG_DIRECTION))
    accuracy = _number(gps.get(GPS_H_ERROR))
    brightness = _number(sub.get(BRIGHTNESS))
    iso = _number(sub.get(ISO_SPEED))

    orientation = int(_number(exif.get(ORIENTATION)) or 1)
    width, height = image.size
    if orientation in (5, 6, 7, 8):
        width, height = height, width
    return PhotoMeta(
        taken_at=taken_at,
        tz_assumed=assumed,
        lat=lat,
        lon=lon,
        gps_accuracy_m=accuracy if accuracy is not None and accuracy >= 0 else None,
        heading_deg=heading % 360 if heading is not None else None,
        altitude_m=altitude if lat is not None else None,
        orientation=orientation,
        width=width,
        height=height,
        make=_text(exif.get(MAKE)),
        model=_text(exif.get(MODEL)),
        software=_text(exif.get(SOFTWARE)),
        exposure_time_s=_number(sub.get(EXPOSURE_TIME)),
        f_number=_number(sub.get(F_NUMBER)),
        iso=int(iso) if iso else None,
        brightness_ev=brightness if brightness is not None and abs(brightness) < 64 else None,
        focal35_mm=_number(sub.get(FOCAL_35MM)) or None,
        digital_zoom_ratio=_number(sub.get(DIGITAL_ZOOM_RATIO)) or None,
    )
