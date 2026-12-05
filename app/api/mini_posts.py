"""Mini program feed endpoints."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_principal
from app.cursor import InvalidCursor
from app.db import get_session
from app.errors import BadCursor
from app.iam import Principal
from app.schemas import PostOut, PostPage
from app.services.feed import SCOPE_ALL, FeedService

router = APIRouter(prefix="/api/mini", tags=["mini-posts"])


@router.get("/posts", response_model=PostPage)
def list_mini_posts(
    scope: Literal["all", "mine"] = Query(default=SCOPE_ALL, description="all: published entries; mine: every own entry"),
    tag: str | None = Query(default=None, max_length=40, pattern=r"^[A-Za-z0-9_.:-]+$"),
    cursor: str | None = Query(default=None, max_length=512),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
) -> PostPage:
    try:
        return FeedService(session).list_posts(principal, scope=scope, tag=tag, cursor=cursor)
    except InvalidCursor as exc:
        raise BadCursor(str(exc)) from exc


@router.get("/posts/{post_id}", response_model=PostOut)
def get_mini_post(
    post_id: UUID,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
) -> PostOut:
    return FeedService(session).get_post(principal, post_id)
