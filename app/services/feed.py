"""Feed and detail queries.

Both endpoints issue a fixed number of statements, independent of the page
size:

1. posts, joined once to the related event and to the author card columns
2. images of the page's post ids, already restricted to sec_check_status = pass
3. the current member's likes over the page's post ids

The author join selects whitelisted columns only, so phone, email and wechat
are never loaded from the database, let alone serialised.
"""

from __future__ import annotations

import uuid
from typing import Any, Sequence

from sqlalchemy import Select, Text, and_, cast, or_, select
from sqlalchemy.orm import Session, aliased

from app.cursor import decode_cursor, encode_cursor, filter_fingerprint
from app.errors import PostNotFound
from app.iam import Principal
from app.models import (
    MiniEvent,
    MiniMemberProfile,
    MiniPost,
    MiniPostImage,
    MiniPostLike,
    to_utc,
)
from app.schemas import AuthorCard, ImageOut, PostOut, PostPage, RelatedEventCard
from app.signing import build_media_url, variant_dimensions

PAGE_SIZE = 10
VISIBLE_IMAGE_STATUS = "pass"
SCOPE_ALL = "all"
SCOPE_MINE = "mine"
LIKE_ESCAPE = "!"


def escape_like(value: str) -> str:
    return value.replace(LIKE_ESCAPE, LIKE_ESCAPE * 2).replace("%", LIKE_ESCAPE + "%").replace("_", LIKE_ESCAPE + "_")


def _author_alias() -> Any:
    return aliased(MiniMemberProfile, name="author")


def build_statement(principal: Principal, *, scope: str | None, tag: str | None) -> Select:
    author = _author_alias()
    statement = (
        select(
            MiniPost.id,
            MiniPost.content,
            MiniPost.tags,
            MiniPost.status,
            MiniPost.review_reason,
            MiniPost.published_at,
            MiniPost.created_at,
            MiniPost.like_count,
            MiniPost.author_member_id,
            MiniEvent.id.label("event_id"),
            MiniEvent.title.label("event_title"),
            author.id.label("author_id"),
            author.nickname.label("author_nickname"),
            author.avatar_url.label("author_avatar_url"),
            author.company_name.label("author_company_name"),
            author.job_title.label("author_job_title"),
            author.is_certified.label("author_is_certified"),
        )
        .select_from(MiniPost)
        .outerjoin(
            MiniEvent,
            and_(MiniEvent.id == MiniPost.related_event_id, MiniEvent.deleted_at.is_(None)),
        )
        .outerjoin(author, author.id == MiniPost.author_member_id)
        .where(
            MiniPost.org_id == principal.org_id,
            MiniPost.site_id == principal.site_id,
            MiniPost.deleted_at.is_(None),
        )
    )
    if scope == SCOPE_ALL:
        statement = statement.where(
            MiniPost.status == "published",
            MiniPost.published_at.is_not(None),
        )
    elif scope == SCOPE_MINE:
        statement = statement.where(MiniPost.author_member_id == principal.member_id)
    if tag:
        pattern = '%"' + escape_like(tag) + '"%'
        statement = statement.where(cast(MiniPost.tags, Text).like(pattern, escape=LIKE_ESCAPE))
    return statement


def _keyset_predicate(sort_column: Any, keyset: tuple[Any, uuid.UUID]) -> Any:
    sort_at, ident = keyset
    return or_(sort_column < sort_at, and_(sort_column == sort_at, MiniPost.id < ident))


class FeedService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_posts(
        self, principal: Principal, *, scope: str, tag: str | None, cursor: str | None
    ) -> PostPage:
        fingerprint = filter_fingerprint(
            "feed",
            scope,
            tag or "",
            str(principal.org_id),
            str(principal.site_id),
        )
        # Per-member binding is deliberately left out: the statement is already
        # scoped to the caller's org, site and identity, so a cursor reused by
        # another member can only page through that member's own rows.
        keyset = decode_cursor(cursor, fingerprint) if cursor else None
        sort_column = MiniPost.published_at if scope == SCOPE_ALL else MiniPost.created_at
        statement = build_statement(principal, scope=scope, tag=tag)
        if keyset is not None:
            statement = statement.where(_keyset_predicate(sort_column, keyset))
        statement = statement.order_by(sort_column.desc(), MiniPost.id.desc()).limit(PAGE_SIZE + 1)
        rows = self._session.execute(statement).all()
        has_more = len(rows) > PAGE_SIZE
        rows = rows[:PAGE_SIZE]
        post_ids = [row.id for row in rows]
        images = self._images_by_post(post_ids)
        liked = self._liked_post_ids(post_ids, principal.member_id)
        items = [self._to_post(row, images, liked, variant="thumb") for row in rows]
        next_cursor = None
        if has_more and rows:
            last = rows[-1]
            sort_at = last.published_at if scope == SCOPE_ALL else last.created_at
            next_cursor = encode_cursor(to_utc(sort_at), last.id, fingerprint)
        return PostPage(items=items, next_cursor=next_cursor, has_more=has_more, page_size=PAGE_SIZE)

    def get_post(self, principal: Principal, post_id: uuid.UUID) -> PostOut:
        statement = build_statement(principal, scope=None, tag=None).where(MiniPost.id == post_id)
        row = self._session.execute(statement).one_or_none()
        if row is None:
            raise PostNotFound()
        if row.status != "published" and row.author_member_id != principal.member_id:
            raise PostNotFound()
        images = self._images_by_post([row.id])
        liked = self._liked_post_ids([row.id], principal.member_id)
        return self._to_post(row, images, liked, variant="large")

    def _images_by_post(self, post_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[Any]]:
        grouped: dict[uuid.UUID, list[Any]] = {post_id: [] for post_id in post_ids}
        if not post_ids:
            return grouped
        statement = (
            select(
                MiniPostImage.post_id,
                MiniPostImage.id,
                MiniPostImage.storage_key,
                MiniPostImage.width,
                MiniPostImage.height,
            )
            .where(
                MiniPostImage.post_id.in_(list(post_ids)),
                MiniPostImage.sec_check_status == VISIBLE_IMAGE_STATUS,
                MiniPostImage.deleted_at.is_(None),
            )
            .order_by(MiniPostImage.post_id, MiniPostImage.sort_order, MiniPostImage.id)
        )
        for row in self._session.execute(statement).all():
            grouped[row.post_id].append(row)
        return grouped

    def _liked_post_ids(
        self, post_ids: Sequence[uuid.UUID], member_id: uuid.UUID
    ) -> set[uuid.UUID]:
        if not post_ids:
            return set()
        statement = select(MiniPostLike.post_id).where(
            MiniPostLike.post_id.in_(list(post_ids)),
            MiniPostLike.member_id == member_id,
            MiniPostLike.deleted_at.is_(None),
        )
        return {row.post_id for row in self._session.execute(statement).all()}

    def _image_out(self, image: Any, variant: str) -> ImageOut:
        url, _expires_at = build_media_url(image.post_id, image.id, variant)
        width, height = variant_dimensions(image.width, image.height, variant)
        return ImageOut(url=url, width=width, height=height, variant=variant)

    def _to_post(
        self,
        row: Any,
        images: dict[uuid.UUID, list[Any]],
        liked: set[uuid.UUID],
        *,
        variant: str,
    ) -> PostOut:
        author = AuthorCard(
            member_id=row.author_id or row.author_member_id,
            nickname=row.author_nickname or "former member",
            avatar_url=row.author_avatar_url,
            company_name=row.author_company_name,
            job_title=row.author_job_title,
            is_certified=bool(row.author_is_certified),
        )
        related_event = None
        if row.event_id is not None:
            related_event = RelatedEventCard(id=row.event_id, title=row.event_title or "")
        return PostOut(
            id=row.id,
            content=row.content,
            tags=list(row.tags or []),
            images=[self._image_out(image, variant) for image in images.get(row.id, [])],
            like_count=int(row.like_count or 0),
            liked_by_me=row.id in liked,
            published_at=to_utc(row.published_at),
            related_event=related_event,
            author=author,
            status=row.status,
            review_reason=row.review_reason if row.status == "rejected" else None,
        )
