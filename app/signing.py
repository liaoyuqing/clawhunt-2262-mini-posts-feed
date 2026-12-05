"""Short-lived signed media URLs and variant dimensions."""

from __future__ import annotations

import hmac
from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID

from app.config import get_settings
from app.models import utcnow

VARIANTS = ("thumb", "large")
SIGNATURE_LENGTH = 40


def fit_dimensions(width: int, height: int, max_width: int) -> tuple[int, int]:
    """Scale down to max_width keeping the aspect ratio; never upscale."""
    if width <= 0 or height <= 0:
        raise ValueError("image dimensions must be positive")
    if width <= max_width:
        return width, height
    scaled_height = max(1, round(height * max_width / width))
    return max_width, scaled_height


def variant_dimensions(width: int, height: int, variant: str) -> tuple[int, int]:
    settings = get_settings()
    if variant == "thumb":
        return fit_dimensions(width, height, settings.thumb_max_width)
    if variant == "large":
        return fit_dimensions(width, height, settings.large_max_width)
    raise ValueError("unknown media variant: " + variant)


def _signature(post_id: UUID, image_id: UUID, variant: str, expires_at: int) -> str:
    message = f"{post_id}:{image_id}:{variant}:{expires_at}".encode("utf-8")
    secret = get_settings().image_signing_secret.encode("utf-8")
    return hmac.new(secret, message, sha256).hexdigest()[:SIGNATURE_LENGTH]


def build_media_url(
    post_id: UUID, image_id: UUID, variant: str, *, issued_at: datetime | None = None
) -> tuple[str, datetime]:
    settings = get_settings()
    issued = issued_at or utcnow()
    if issued.tzinfo is None:
        issued = issued.replace(tzinfo=timezone.utc)
    expires_at = int(issued.timestamp()) + settings.image_url_ttl_seconds
    signature = _signature(post_id, image_id, variant, expires_at)
    path = f"/media/mini-posts/{post_id}/{image_id}/{variant}.png?exp={expires_at}&sig={signature}"
    base = settings.media_public_base_url.rstrip("/")
    url = base + path if base else path
    return url, datetime.fromtimestamp(expires_at, timezone.utc)


def verify_media_url(
    post_id: UUID,
    image_id: UUID,
    variant: str,
    expires_at: int,
    signature: str,
    *,
    now: datetime | None = None,
) -> bool:
    if variant not in VARIANTS:
        return False
    current = now or utcnow()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    if int(current.timestamp()) >= expires_at:
        return False
    expected = _signature(post_id, image_id, variant, expires_at)
    return hmac.compare_digest(expected, signature)
