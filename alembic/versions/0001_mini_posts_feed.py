"""mini posts feed tables

Revision ID: 0001_mini_posts_feed
Revises:
Create Date: 2026-12-05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_mini_posts_feed"
down_revision = None
branch_labels = None
depends_on = None

TAGS_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _scope_columns() -> list[sa.Column]:
    return [
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "mini_member_profiles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("nickname", sa.String(length=64), nullable=False),
        sa.Column("avatar_url", sa.String(length=512), nullable=True),
        sa.Column("company_name", sa.String(length=128), nullable=True),
        sa.Column("job_title", sa.String(length=64), nullable=True),
        sa.Column("is_certified", sa.Boolean(), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("email", sa.String(length=128), nullable=True),
        sa.Column("wechat", sa.String(length=64), nullable=True),
        *_scope_columns(),
    )
    op.create_index("ix_mini_member_profiles_org_site", "mini_member_profiles", ["org_id", "site_id"])

    op.create_table(
        "mini_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        *_scope_columns(),
    )
    op.create_index("ix_mini_events_org_site", "mini_events", ["org_id", "site_id"])

    op.create_table(
        "mini_posts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("author_member_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("tags", TAGS_TYPE, nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("like_count", sa.Integer(), nullable=False),
        sa.Column("related_event_id", sa.Uuid(), nullable=True),
        *_scope_columns(),
        sa.CheckConstraint(
            "status IN ('draft', 'pending_review', 'published', 'rejected')",
            name="ck_mini_posts_status",
        ),
    )
    op.create_index("ix_mini_posts_site_feed", "mini_posts", ["site_id", "published_at", "id"])
    op.create_index("ix_mini_posts_author_created", "mini_posts", ["author_member_id", "created_at", "id"])
    op.create_index("ix_mini_posts_org_site_deleted", "mini_posts", ["org_id", "site_id", "deleted_at"])

    op.create_table(
        "mini_post_images",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("post_id", sa.Uuid(), sa.ForeignKey("mini_posts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("storage_key", sa.String(length=256), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("sec_check_status", sa.String(length=16), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        *_scope_columns(),
        sa.CheckConstraint(
            "sec_check_status IN ('pass', 'risky', 'pending', 'blocked')",
            name="ck_mini_post_images_sec_status",
        ),
    )
    op.create_index("ix_mini_post_images_post", "mini_post_images", ["post_id", "sort_order"])

    op.create_table(
        "mini_post_likes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("post_id", sa.Uuid(), sa.ForeignKey("mini_posts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        *_scope_columns(),
        sa.UniqueConstraint("post_id", "member_id", name="uq_mini_post_likes_post_member"),
    )
    op.create_index("ix_mini_post_likes_member_post", "mini_post_likes", ["member_id", "post_id"])


def downgrade() -> None:
    op.drop_index("ix_mini_post_likes_member_post", table_name="mini_post_likes")
    op.drop_table("mini_post_likes")
    op.drop_index("ix_mini_post_images_post", table_name="mini_post_images")
    op.drop_table("mini_post_images")
    op.drop_index("ix_mini_posts_org_site_deleted", table_name="mini_posts")
    op.drop_index("ix_mini_posts_author_created", table_name="mini_posts")
    op.drop_index("ix_mini_posts_site_feed", table_name="mini_posts")
    op.drop_table("mini_posts")
    op.drop_index("ix_mini_events_org_site", table_name="mini_events")
    op.drop_table("mini_events")
    op.drop_index("ix_mini_member_profiles_org_site", table_name="mini_member_profiles")
    op.drop_table("mini_member_profiles")
