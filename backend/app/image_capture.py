"""Read structured capture fields stored in a photograph.

Values come from EXIF and GPS tags on the original bytes. Missing tags stay
absent. Nothing is inferred from pixels or from complaint text.
"""
import io
import math
import re
from PIL import Image, UnidentifiedImageError
from PIL.ExifTags import Base, GPSTAGS, IFD

_TIMESTAMP = re.compile(r"\d{4}:\d{2}:\d{2} \d{2}:\d{2}:\d{2}")
_DATE = re.compile(r"\d{4}:\d{2}:\d{2}")


def read_capture(raw: bytes) -> dict:
    try:
        with Image.open(io.BytesIO(raw)) as image:
            exif = image.getexif()
            if not exif:
                return {}
            gps = _named(exif.get_ifd(IFD.GPSInfo), GPSTAGS)
            details = exif.get_ifd(IFD.Exif)
            return _capture(exif, details, gps)
    except (UnidentifiedImageError, OSError, ValueError, TypeError):
        return {}


def apply_to_draft(draft, capture: dict | None) -> None:
    if not capture or draft.latitude is not None or draft.longitude is not None:
        return
    latitude = capture.get("latitude")
    longitude = capture.get("longitude")
    if not _finite(latitude) or not _finite(longitude):
        return
    draft.latitude = float(latitude)
    draft.longitude = float(longitude)
    draft.location_source = "gps"
    accuracy = capture.get("horizontal_accuracy_m")
    if _finite(accuracy) and accuracy >= 0:
        draft.location_uncertainty_m = float(accuracy)


def with_capture(result: dict, capture: dict | None) -> dict:
    described = describe_capture(capture)
    if not described["observations"]:
        return result
    merged = dict(result)
    merged["observations"] = _list(result.get("observations")) + described["observations"]
    merged["limitations"] = _list(result.get("limitations")) + described["limitations"]
    merged["capture"] = capture
    return merged


def describe_capture(capture: dict | None) -> dict:
    observations: list[str] = []
    limitations: list[str] = []
    if not capture:
        return {"observations": observations, "limitations": limitations}
    latitude = capture.get("latitude")
    longitude = capture.get("longitude")
    if _finite(latitude) and _finite(longitude):
        observations.append(f"Embedded GPS latitude {_format(latitude, 7)}, longitude {_format(longitude, 7)}.")
        limitations.append("Coordinates were read from metadata embedded in the photograph. They record the device position stored by the camera and do not confirm the issue location.")
    accuracy = capture.get("horizontal_accuracy_m")
    if _finite(accuracy) and accuracy >= 0:
        observations.append(f"Embedded GPS horizontal accuracy {_format(accuracy, 3)} metres.")
    altitude = capture.get("altitude_m")
    if _finite(altitude):
        observations.append(f"Embedded GPS altitude {_format(altitude, 3)} metres.")
    heading = capture.get("heading_degrees")
    if _finite(heading):
        reference = capture.get("heading_reference")
        if reference in {"T", "M"}:
            observations.append(f"Embedded image direction {_format(heading, 2)} degrees, reference {reference}.")
        else:
            observations.append(f"Embedded image direction {_format(heading, 2)} degrees.")
    captured_at = capture.get("captured_at")
    if isinstance(captured_at, str) and captured_at:
        observations.append(f"Embedded capture time {captured_at}.")
    identity = " ".join(part for part in (capture.get("camera_make"), capture.get("camera_model")) if isinstance(part, str) and part)
    if identity:
        observations.append(f"Embedded camera identity {identity}.")
    return {"observations": observations, "limitations": limitations}


def _capture(exif, details, gps: dict) -> dict:
    capture: dict = {}
    latitude = _coordinate(gps.get("GPSLatitude"), _letter(gps.get("GPSLatitudeRef")), "N", "S", -90, 90)
    longitude = _coordinate(gps.get("GPSLongitude"), _letter(gps.get("GPSLongitudeRef")), "E", "W", -180, 180)
    if latitude is not None and longitude is not None:
        capture["latitude"] = latitude
        capture["longitude"] = longitude
    altitude = _altitude(gps.get("GPSAltitude"), gps.get("GPSAltitudeRef"))
    if altitude is not None:
        capture["altitude_m"] = altitude
    heading = _range(gps.get("GPSImgDirection"), 0, 360, 2)
    if heading is not None:
        capture["heading_degrees"] = heading
        reference = _letter(gps.get("GPSImgDirectionRef"))
        if reference in {"T", "M"}:
            capture["heading_reference"] = reference
    accuracy = _range(gps.get("GPSHPositioningError"), 0, None, 3)
    if accuracy is not None:
        capture["horizontal_accuracy_m"] = accuracy
    captured_at = _timestamp(details.get(Base.DateTimeOriginal) if details else None) or _timestamp(exif.get(Base.DateTimeOriginal)) or _gps_time(gps)
    if captured_at:
        capture["captured_at"] = captured_at
    make = _text(exif.get(Base.Make))
    model = _text(exif.get(Base.Model))
    if make:
        capture["camera_make"] = make
    if model:
        capture["camera_model"] = model
    return capture


def _named(ifd, names: dict) -> dict:
    if not ifd:
        return {}
    return {names[key]: value for key, value in ifd.items() if key in names}


def _coordinate(value, reference: str | None, positive: str, negative: str, low: float, high: float) -> float | None:
    if reference not in {positive, negative} or not isinstance(value, (tuple, list)) or len(value) != 3:
        return None
    parts = [_number(part) for part in value]
    if any(part is None or part < 0 for part in parts):
        return None
    decimal = parts[0] + parts[1] / 60 + parts[2] / 3600
    if reference == negative:
        decimal = -decimal
    if not math.isfinite(decimal) or decimal < low or decimal > high:
        return None
    return round(decimal, 7)


def _altitude(value, reference) -> float | None:
    magnitude = _number(value)
    if magnitude is None or magnitude < 0:
        return None
    if reference in (1, b"\x01", "1"):
        magnitude = -magnitude
    elif reference not in (None, 0, b"\x00", "0"):
        return None
    return round(magnitude, 3)


def _range(value, low: float, high: float | None, places: int) -> float | None:
    number = _number(value)
    if number is None or number < low or (high is not None and number > high):
        return None
    return round(number, places)


def _gps_time(gps: dict) -> str | None:
    date = _text(gps.get("GPSDateStamp"), 10)
    clock = gps.get("GPSTimeStamp")
    if date is None or not _DATE.fullmatch(date) or not isinstance(clock, (tuple, list)) or len(clock) != 3:
        return None
    parts = [_number(part) for part in clock]
    if any(part is None for part in parts):
        return None
    hour, minute, second = parts
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second < 61):
        return None
    return _timestamp(f"{date} {int(hour):02d}:{int(minute):02d}:{int(second):02d}")


def _timestamp(value) -> str | None:
    text = _text(value, 19)
    if text is None or not _TIMESTAMP.fullmatch(text):
        return None
    year, month, day, hour, minute, second = (int(part) for part in text.replace(" ", ":").split(":"))
    if not (1 <= month <= 12 and 1 <= day <= 31 and hour <= 23 and minute <= 59 and second <= 60):
        return None
    return text


def _letter(value) -> str | None:
    text = _text(value, 8)
    if text is None:
        return None
    text = text.upper()
    if len(text) == 1 and text in {"N", "S", "E", "W", "T", "M"}:
        return text
    return None


def _text(value, limit: int = 64) -> str | None:
    if isinstance(value, bytes):
        value = value.split(b"\x00", 1)[0].decode("utf-8", "replace")
    if not isinstance(value, str):
        return None
    value = value.replace("\x00", "").strip()
    if not value or len(value) > limit:
        return None
    return value


def _number(value) -> float | None:
    try:
        if isinstance(value, tuple) and len(value) == 2:
            denominator = float(value[1])
            if denominator == 0:
                return None
            number = float(value[0]) / denominator
        else:
            number = float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _finite(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _format(number: float, places: int) -> str:
    return format(round(float(number), places), f".{places}f").rstrip("0").rstrip(".")


def _list(value) -> list:
    return list(value) if isinstance(value, list) else []
