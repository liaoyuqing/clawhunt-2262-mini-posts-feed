"""AC5: the author card never carries phone, email or wechat keys."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import FORBIDDEN_AUTHOR_KEYS, AuthorCard, assert_no_contact_keys, walk_keys


def test_recursive_key_scan_finds_no_contact_keys(client, factory, auth, evidence):
    author = factory.member(
        "Ava Chen",
        phone="000-0000-0000",
        email="member.one@example.internal",
        wechat="wx_stub_one",
    )
    viewer = factory.member("Bo Lin", phone="000-0000-0001", email="member.two@example.internal")
    author_token = factory.login(author)
    viewer_token = factory.login(viewer)
    post = factory.post(author, published_at=factory.base_time, content="log entry")
    factory.image(post, sec_check_status="pass")
    factory.commit()

    payloads = {}
    payloads["list seen by another member"] = client.get(
        "/api/mini/posts", headers={"X-Member-Token": viewer_token}
    ).json()
    payloads["list seen by the author"] = client.get(
        "/api/mini/posts", headers={"X-Member-Token": author_token}
    ).json()
    payloads["detail seen by another member"] = client.get(
        f"/api/mini/posts/{post.id}", headers={"X-Member-Token": viewer_token}
    ).json()
    payloads["detail seen by the author"] = client.get(
        f"/api/mini/posts/{post.id}", headers={"X-Member-Token": author_token}
    ).json()

    lines = ["AC5 recursive author card key scan"]
    for label, payload in payloads.items():
        keys = walk_keys(payload)
        leaked = keys & FORBIDDEN_AUTHOR_KEYS
        assert leaked == set(), (label, leaked)
        assert_no_contact_keys(payload)
        author_keys = sorted(walk_keys(payload["items"][0]["author"] if "items" in payload else payload["author"]))
        assert author_keys == [
            "avatar_url",
            "company_name",
            "is_certified",
            "job_title",
            "member_id",
            "nickname",
        ]
        lines.append(f"{label}: keys scanned={len(keys)} contact keys={len(leaked)}")

    body = "".join(response.text for response in [
        client.get("/api/mini/posts", headers={"X-Member-Token": author_token}),
        client.get("/api/mini/posts", headers={"X-Member-Token": viewer_token}),
        client.get(f"/api/mini/posts/{post.id}", headers={"X-Member-Token": author_token}),
    ])
    for value in ("000-0000-0000", "member.one@example.internal", "wx_stub_one"):
        assert value not in body
    lines.append("contact values from the profile row found in any body: 0")

    evidence("ac5-author-whitelist.log", lines)


def test_author_card_model_rejects_extra_contact_fields() -> None:
    with pytest.raises(ValidationError):
        AuthorCard(
            member_id="00000000-0000-0000-0000-000000000001",
            nickname="Bo Lin",
            phone="000-0000-0002",
        )


def test_reverse_control_detects_a_leaked_key() -> None:
    bad = {"items": [{"author": {"member_id": "x", "nickname": "y", "phone": "000-0000-0003"}}]}
    with pytest.raises(ValueError):
        assert_no_contact_keys(bad)
    assert walk_keys(bad) & FORBIDDEN_AUTHOR_KEYS == {"phone"}
