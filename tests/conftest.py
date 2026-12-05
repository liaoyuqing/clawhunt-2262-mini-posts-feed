"""Shared fixtures: engine, session, app client, data factory, evidence sink."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

os.environ.setdefault("MINI_IMAGE_SIGNING_SECRET", "test-signing-secret-not-for-production")
os.environ.setdefault("MINI_DATABASE_URL", "sqlite+pysqlite:///:memory:")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db import get_session
from app.iam import Principal, StubIAM, get_iam
from app.main import create_app
from app.models import (
    Base,
    MiniEvent,
    MiniMemberProfile,
    MiniPost,
    MiniPostImage,
    MiniPostLike,
)

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()


@pytest.fixture(scope="session")
def engine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    if TEST_DATABASE_URL:
        url = TEST_DATABASE_URL
    else:
        path = tmp_path_factory.mktemp("db") / "feed-test.db"
        url = "sqlite+pysqlite:///" + path.as_posix()
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, future=True, connect_args=connect_args)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_tables(engine: Engine) -> Iterator[None]:
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    yield


@pytest.fixture()
def session(engine: Engine) -> Iterator[Session]:
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False, future=True)
    with factory() as session:
        yield session


@pytest.fixture()
def tokens() -> dict[str, Principal]:
    return {}


@pytest.fixture()
def client(session: Session, tokens: dict[str, Principal]) -> Iterator[TestClient]:
    app = create_app()
    iam = StubIAM(tokens)
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_iam] = lambda: iam
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def evidence() -> "EvidenceSink":
    return EvidenceSink()


class EvidenceSink:
    """Record measured values, and mirror them into EVIDENCE_DIR when set."""

    def __init__(self) -> None:
        self.directory = os.environ.get("EVIDENCE_DIR", "").strip()

    def __call__(self, name: str, lines: list[str]) -> Path | None:
        body = "\n".join(lines) + "\n"
        print(body)
        if not self.directory:
            return None
        target = Path(self.directory)
        target.mkdir(parents=True, exist_ok=True)
        path = target / name
        path.write_text(body, encoding="utf-8")
        return path


@pytest.fixture()
def db_label(engine: Engine) -> str:
    dialect = engine.dialect.name
    with engine.connect() as connection:
        if dialect == "postgresql":
            version = connection.exec_driver_sql("SHOW server_version").scalar()
        else:
            version = connection.exec_driver_sql("select sqlite_version()").scalar()
    return f"dialect={dialect} server_version={version}"


class Factory:
    """Builds synthetic feed data. No real person or company is represented."""

    def __init__(self, session: Session, tokens: dict[str, Principal]) -> None:
        self.session = session
        self.tokens = tokens
        self.org_id = uuid.uuid4()
        self.site_id = uuid.uuid4()
        self.base_time = datetime(2026, 5, 1, 8, 0, tzinfo=timezone.utc)

    def member(
        self,
        nickname: str = "Ava Chen",
        *,
        certified: bool = True,
        phone: str = "000-0000-0000",
        email: str = "member.one@example.internal",
        wechat: str = "wx_stub_one",
        company: str = "Northwind Marine Ltd",
        job_title: str = "Operations Lead",
        org_id: uuid.UUID | None = None,
        site_id: uuid.UUID | None = None,
    ) -> MiniMemberProfile:
        profile = MiniMemberProfile(
            org_id=org_id or self.org_id,
            site_id=site_id or self.site_id,
            nickname=nickname,
            avatar_url="https://cdn.example.internal/avatars/stub.png",
            company_name=company,
            job_title=job_title,
            is_certified=certified,
            phone=phone,
            email=email,
            wechat=wechat,
        )
        self.session.add(profile)
        self.session.flush()
        return profile

    def login(self, profile: MiniMemberProfile, *, site_id: uuid.UUID | None = None) -> str:
        token = "tok-" + profile.id.hex[:12]
        self.tokens[token] = Principal(
            member_id=profile.id,
            org_id=profile.org_id,
            site_id=site_id or profile.site_id,
            display_name=profile.nickname,
        )
        return token

    def post(
        self,
        author: MiniMemberProfile,
        *,
        status: str = "published",
        published_at: datetime | None = None,
        content: str | None = None,
        tags: list[str] | None = None,
        review_reason: str | None = None,
        like_count: int = 0,
        deleted: bool = False,
        event_title: str | None = None,
        site_id: uuid.UUID | None = None,
        created_at: datetime | None = None,
    ) -> MiniPost:
        related_event_id = None
        if event_title:
            event = MiniEvent(
                org_id=author.org_id,
                site_id=site_id or author.site_id,
                title=event_title,
            )
            self.session.add(event)
            self.session.flush()
            related_event_id = event.id
        if published_at is None and status == "published":
            published_at = self.base_time
        post = MiniPost(
            org_id=author.org_id,
            site_id=site_id or author.site_id,
            author_member_id=author.id,
            content=content or ("Log entry " + uuid.uuid4().hex[:8]),
            tags=list(tags if tags is not None else ["sailing", "log"]),
            status=status,
            review_reason=review_reason,
            published_at=published_at,
            like_count=like_count,
            related_event_id=related_event_id,
            deleted_at=self.base_time if deleted else None,
            created_at=created_at or self.base_time,
        )
        self.session.add(post)
        self.session.flush()
        return post

    def image(
        self,
        post: MiniPost,
        *,
        sec_check_status: str = "pass",
        width: int = 1200,
        height: int = 800,
        sort_order: int = 0,
        storage_key: str | None = None,
    ) -> MiniPostImage:
        image = MiniPostImage(
            org_id=post.org_id,
            site_id=post.site_id,
            post_id=post.id,
            storage_key=storage_key or ("posts/" + post.id.hex + "/" + uuid.uuid4().hex[:8] + ".png"),
            width=width,
            height=height,
            sec_check_status=sec_check_status,
            sort_order=sort_order,
        )
        self.session.add(image)
        self.session.flush()
        return image

    def like(self, post: MiniPost, member: MiniMemberProfile) -> MiniPostLike:
        like = MiniPostLike(
            org_id=post.org_id,
            site_id=post.site_id,
            post_id=post.id,
            member_id=member.id,
        )
        self.session.add(like)
        self.session.flush()
        return like

    def commit(self) -> None:
        self.session.commit()


@pytest.fixture()
def factory(session: Session, tokens: dict[str, Principal]) -> Factory:
    return Factory(session, tokens)


@pytest.fixture()
def auth() -> "object":
    def _auth(token: str) -> dict[str, str]:
        return {"X-Member-Token": token}

    return _auth
