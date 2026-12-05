"""Opaque keyset cursor: (sort_at, id) plus a filter fingerprint."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from datetime import datetime, timezone
from uuid import UUID

CURSOR_PREFIX = "c1."
CURSOR_VERSION = 1
SEPARATOR = chr(31)


class InvalidCursor(ValueError):
    pass


def filter_fingerprint(*parts: str) -> str:
    digest = hashlib.sha256(SEPARATOR.join(parts).encode("utf-8")).hexdigest()
    return digest[:12]


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def encode_cursor(sort_at: datetime, ident: UUID, fingerprint: str) -> str:
    payload = {
        "v": CURSOR_VERSION,
        "t": _to_utc(sort_at).isoformat(timespec="microseconds"),
        "i": str(ident),
        "f": fingerprint,
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    return CURSOR_PREFIX + body


def decode_cursor(raw: str, fingerprint: str) -> tuple[datetime, UUID]:
    if not raw.startswith(CURSOR_PREFIX):
        raise InvalidCursor("cursor is not in the c1 format")
    body = raw[len(CURSOR_PREFIX):]
    padded = body + "=" * (-len(body) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (binascii.Error, ValueError, UnicodeDecodeError) as exc:
        raise InvalidCursor("cursor payload is not decodable") from exc
    if not isinstance(payload, dict):
        raise InvalidCursor("cursor payload must be an object")
    if payload.get("v") != CURSOR_VERSION:
        raise InvalidCursor("cursor version is not supported")
    if payload.get("f") != fingerprint:
        raise InvalidCursor("cursor does not belong to the current filter")
    try:
        sort_at = _to_utc(datetime.fromisoformat(str(payload["t"])))
        ident = UUID(str(payload["i"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidCursor("cursor payload is malformed") from exc
    return sort_at, ident
