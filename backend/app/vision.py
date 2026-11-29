"""Keyless image inspection: validation, not object classification."""
import hashlib
import io
import warnings
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 20_000_000
EVIDENCE_MEDIA_TYPES = ("image/jpeg", "image/png", "application/pdf", "video/mp4", "video/quicktime", "video/webm")
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

class InvalidImage(ValueError): pass

def sanitize_image(raw: bytes) -> tuple[bytes, str, int, int, str]:
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise InvalidImage("Image must be between 1 byte and 5 MiB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                if image.format not in {"JPEG", "PNG"} or getattr(image, "n_frames", 1) != 1:
                    raise InvalidImage("Only single-frame JPEG and PNG images are supported")
                if image.width * image.height > MAX_PIXELS: raise InvalidImage("Image dimensions are too large")
                image.load()
                image = ImageOps.exif_transpose(image)
                if image.mode not in ("RGB", "RGBA"): image = image.convert("RGB")
                clean = Image.new(image.mode, image.size)
                clean.paste(image)
                buffer = io.BytesIO()
                clean.save(buffer, format="PNG", optimize=True)
                data = buffer.getvalue()
                if len(data) > MAX_UPLOAD_BYTES: raise InvalidImage("Sanitized image exceeds 5 MiB")
                return data, "image/png", clean.width, clean.height, hashlib.sha256(data).hexdigest()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        if isinstance(exc, InvalidImage): raise
        raise InvalidImage("Invalid or unsupported image") from exc

def sanitize_citizen_evidence(raw: bytes, content_type: str | None) -> tuple[bytes, str, int, int, str]:
    if content_type in {"image/jpeg", "image/png"}:
        return sanitize_image(raw)
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise InvalidImage("Evidence must be between 1 byte and 5 MiB")
    media_type = (content_type or "").split(";", 1)[0].strip().lower()
    if media_type == "application/pdf" and raw.startswith(b"%PDF-"):
        return raw, media_type, 0, 0, hashlib.sha256(raw).hexdigest()
    if media_type in {"video/mp4", "video/quicktime"} and len(raw) > 12 and raw[4:8] == b"ftyp":
        return raw, media_type, 0, 0, hashlib.sha256(raw).hexdigest()
    if media_type == "video/webm" and raw.startswith(b"\x1a\x45\xdf\xa3"):
        return raw, media_type, 0, 0, hashlib.sha256(raw).hexdigest()
    raise InvalidImage("Invalid or unsupported evidence file")

def image_evidence(media_type: str) -> bool:
    return media_type in {"image/jpeg", "image/png"}

def assess_keyless(width: int, height: int) -> dict:
    low_resolution = min(width, height) < 300
    return {"provider": "keyless", "mode": "validation_only", "image_quality": "low_resolution" if low_resolution else "dimensions_acceptable", "observations": [], "candidate_categories": [], "classification_available": False, "requires_clarification": True, "clarification_questions": ["What issue does this image show?"], "limitations": ["No image classifier is configured.", "Image dimensions do not establish focus or visual quality.", "A photograph cannot establish location, responsibility, cause, or repair completion."]}
