"""SQLAlchemy 2.0 models for the mini posts feed.

Every business table carries the platform-wide columns: id (UUID), org_id,
site_id, created_at, created_by, updated_at and deleted_at (soft delete).
Member profile rows mirror the S2-IAM projection and keep the contact
columns (phone, email, wechat) that this API must never expose.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JSONType = JSON().with_variant(JSONB(), "postgresql")

POST_STATUSES = ("draft", "pending_review", "published", "rejected")
IMAGE_SEC_STATUSES = ("pass", "risky", "pending", "blocked")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_utc(value: datetime | None) -> datetime | None:
    """Normalise a database value to an aware UTC datetime."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    pass


class ScopedColumns:
    """Columns carried by every business table in this service."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MiniMemberProfile(Base, ScopedColumns):
    """Read model of a member, projected from S2-IAM plus the CRM profile."""

    __tablename__ = "mini_member_profiles"

    nickname: Mapped[str] = mapped_column(String(64), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    company_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    job_title: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_certified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    email: Mapped[str | None] = mapped_column(String(128), nullable=True)
    wechat: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        Index("ix_mini_member_profiles_org_site", "org_id", "site_id"),
    )


class MiniEvent(Base, ScopedColumns):
    """Sailing event that a log entry can point at."""

    __tablename__ = "mini_events"

    title: Mapped[str] = mapped_column(String(200), nullable=False)

    __table_args__ = (
        Index("ix_mini_events_org_site", "org_id", "site_id"),
    )


class MiniPost(Base, ScopedColumns):
    __tablename__ = "mini_posts"

    author_member_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    like_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    related_event_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'pending_review', 'published', 'rejected')",
            name="ck_mini_posts_status",
        ),
        Index("ix_mini_posts_site_feed", "site_id", "published_at", "id"),
        Index("ix_mini_posts_author_created", "author_member_id", "created_at", "id"),
        Index("ix_mini_posts_org_site_deleted", "org_id", "site_id", "deleted_at"),
    )


class MiniPostImage(Base, ScopedColumns):
    __tablename__ = "mini_post_images"

    post_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("mini_posts.id", ondelete="CASCADE"), nullable=False
    )
    storage_key: Mapped[str] = mapped_column(String(256), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    sec_check_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        CheckConstraint(
            "sec_check_status IN ('pass', 'risky', 'pending', 'blocked')",
            name="ck_mini_post_images_sec_status",
        ),
        Index("ix_mini_post_images_post", "post_id", "sort_order"),
    )


class MiniPostLike(Base, ScopedColumns):
    __tablename__ = "mini_post_likes"

    post_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("mini_posts.id", ondelete="CASCADE"), nullable=False
    )
    member_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)

    __table_args__ = (
        UniqueConstraint("post_id", "member_id", name="uq_mini_post_likes_post_member"),
        Index("ix_mini_post_likes_member_post", "member_id", "post_id"),
    )
