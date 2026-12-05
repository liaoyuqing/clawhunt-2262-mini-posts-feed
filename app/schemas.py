"""Response models. The author card is a closed whitelist."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

AUTHOR_CARD_FIELDS = (
    "member_id",
    "nickname",
    "avatar_url",
    "company_name",
    "job_title",
    "is_certified",
)

FORBIDDEN_AUTHOR_KEYS = frozenset(
    {
        "phone",
        "phone_number",
        "mobile",
        "email",
        "email_address",
        "wechat",
        "wechat_id",
        "weixin",
    }
)


class AuthorCard(BaseModel):
    """The only author fields this API may emit, for any viewer."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    member_id: UUID
    nickname: str
    avatar_url: str | None = None
    company_name: str | None = None
    job_title: str | None = None
    is_certified: bool = False


class ImageOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str
    width: int
    height: int
    variant: Literal["thumb", "large"]


class RelatedEventCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    title: str


class PostOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    content: str
    tags: list[str]
    images: list[ImageOut]
    like_count: int
    liked_by_me: bool
    published_at: datetime | None
    related_event: RelatedEventCard | None
    author: AuthorCard
    status: str
    review_reason: str | None = None


class PostPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PostOut]
    next_cursor: str | None
    has_more: bool
    page_size: int


def walk_keys(node: object) -> set[str]:
    """Collect every object key in a nested JSON-compatible value."""
    found: set[str] = set()
    stack: list[object] = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for key, value in current.items():
                found.add(key)
                stack.append(value)
        elif isinstance(current, list):
            stack.extend(current)
    return found


def assert_no_contact_keys(payload: object) -> None:
    """Raise when any contact key leaks into a response payload."""
    leaked = walk_keys(payload) & FORBIDDEN_AUTHOR_KEYS
    if leaked:
        raise ValueError("forbidden contact keys in payload: " + ", ".join(sorted(leaked)))
