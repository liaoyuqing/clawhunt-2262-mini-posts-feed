"""Signed media delivery.

The signature is stateless: it binds post id, image id, variant and expiry,
so the CDN edge can validate a link without a database round trip. In this
delivery the handler returns a tiny preview PNG instead of streaming from
object storage; the signature check is the behaviour under test.
"""

from __future__ import annotations

import base64
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.errors import ApiError
from app.signing import VARIANTS, verify_media_url

router = APIRouter(prefix="/media", tags=["media"])

PREVIEW_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


@router.get("/mini-posts/{post_id}/{image_id}/{variant}.png", response_class=Response)
def read_media(
    post_id: UUID,
    image_id: UUID,
    variant: str,
    exp: int = Query(..., description="unix expiry stamped into the link"),
    sig: str = Query(..., max_length=64, description="HMAC over post, image, variant and expiry"),
) -> Response:
    if variant not in VARIANTS:
        raise ApiError("unknown media variant", status_code=404, code="MEDIA_NOT_FOUND")
    if not verify_media_url(post_id, image_id, variant, exp, sig):
        raise ApiError("media signature is invalid or expired", status_code=403, code="INVALID_SIGNATURE")
    return Response(
        content=PREVIEW_PNG,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )
