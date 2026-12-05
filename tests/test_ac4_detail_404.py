"""AC4: another member's unpublished entry is a 404, not a leaked draft."""

from __future__ import annotations

import uuid


def _detail(client, token: str, post_id) -> object:
    return client.get(f"/api/mini/posts/{post_id}", headers={"X-Member-Token": token})


def test_unpublished_entries_of_other_members_are_404(client, factory, evidence):
    author = factory.member("Ava Chen")
    other = factory.member("Bo Lin", phone="000-0000-0001", email="member.two@example.internal")
    author_token = factory.login(author)
    other_token = factory.login(other)

    published = factory.post(author, published_at=factory.base_time, content="published entry")
    pending = factory.post(author, status="pending_review", published_at=None, content="pending entry")
    rejected = factory.post(
        author,
        status="rejected",
        published_at=None,
        review_reason="photo contains a third party face",
        content="rejected entry",
    )
    draft = factory.post(author, status="draft", published_at=None, content="draft entry")
    removed = factory.post(author, published_at=factory.base_time, content="removed entry", deleted=True)
    factory.commit()

    checks = []
    for label, post_id, token, expected in [
        ("other member reads a published entry", published.id, other_token, 200),
        ("other member reads a pending entry", pending.id, other_token, 404),
        ("other member reads a rejected entry", rejected.id, other_token, 404),
        ("other member reads a draft", draft.id, other_token, 404),
        ("owner reads the rejected entry", rejected.id, author_token, 200),
        ("owner reads the pending entry", pending.id, author_token, 200),
        ("anyone reads a soft deleted entry", removed.id, author_token, 404),
        ("anyone reads an unknown id", uuid.uuid4(), author_token, 404),
    ]:
        response = _detail(client, token, post_id)
        checks.append((label, response.status_code, expected))
        assert response.status_code == expected, (label, response.status_code, response.text)
        if expected == 404:
            assert response.json()["code"] == "POST_NOT_FOUND"

    owner_view = _detail(client, author_token, rejected.id)
    assert owner_view.json()["status"] == "rejected"
    assert owner_view.json()["review_reason"] == "photo contains a third party face"
    other_view = _detail(client, other_token, published.id)
    assert other_view.json()["review_reason"] is None

    evidence("ac4-detail-404.log", [
        "AC4 detail visibility",
    ] + [f"{label}: status={status} expected={expected}" for label, status, expected in checks])


def test_entry_of_another_site_is_404(client, factory):
    author = factory.member("Cy Wu")
    other_site = uuid.uuid4()
    token = factory.login(author)
    foreign = factory.post(author, published_at=factory.base_time, site_id=other_site)
    factory.commit()

    response = _detail(client, token, foreign.id)
    assert response.status_code == 404
    assert response.json()["code"] == "POST_NOT_FOUND"
