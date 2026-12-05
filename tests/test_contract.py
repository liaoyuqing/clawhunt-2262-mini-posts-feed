"""Contract tests: authentication, scopes, tag filter and site isolation."""

from __future__ import annotations

import uuid

from datetime import timedelta


def test_missing_or_unknown_token_is_403_need_auth(client, factory):
    author = factory.member("Ava Chen")
    factory.post(author, published_at=factory.base_time)
    factory.commit()

    anonymous = client.get("/api/mini/posts")
    assert anonymous.status_code == 403
    assert anonymous.json()["code"] == "NEED_AUTH"

    unknown = client.get("/api/mini/posts", headers={"X-Member-Token": "not-a-token"})
    assert unknown.status_code == 403
    assert unknown.json()["code"] == "NEED_AUTH"

    anonymous_detail = client.get(f"/api/mini/posts/{uuid.uuid4()}")
    assert anonymous_detail.status_code == 403
    assert anonymous_detail.json()["code"] == "NEED_AUTH"


def test_scope_mine_returns_every_own_status_and_hides_others(client, factory):
    author = factory.member("Ava Chen")
    other = factory.member("Bo Lin")
    token = factory.login(author)

    factory.post(
        author,
        published_at=factory.base_time + timedelta(minutes=1),
        content="published",
        created_at=factory.base_time + timedelta(minutes=3),
    )
    factory.post(
        author,
        status="pending_review",
        published_at=None,
        content="pending",
        created_at=factory.base_time + timedelta(minutes=2),
    )
    factory.post(
        author,
        status="rejected",
        published_at=None,
        content="rejected",
        review_reason="caption needs a location tag",
        created_at=factory.base_time + timedelta(minutes=1),
    )
    factory.post(other, published_at=factory.base_time + timedelta(minutes=2), content="someone else")
    factory.commit()

    response = client.get("/api/mini/posts", params={"scope": "mine"}, headers={"X-Member-Token": token})
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["content"] for item in items] == ["published", "pending", "rejected"]
    by_content = {item["content"]: item for item in items}
    assert by_content["rejected"]["review_reason"] == "caption needs a location tag"
    assert by_content["pending"]["review_reason"] is None
    assert by_content["published"]["review_reason"] is None


def test_scope_all_only_lists_published_entries(client, factory):
    author = factory.member("Cy Wu")
    token = factory.login(author)
    factory.post(author, published_at=factory.base_time, content="visible")
    factory.post(author, status="pending_review", published_at=None, content="pending")
    factory.post(author, status="draft", published_at=None, content="draft")
    factory.post(author, published_at=factory.base_time, content="deleted", deleted=True)
    factory.commit()

    response = client.get("/api/mini/posts", headers={"X-Member-Token": token})
    assert response.status_code == 200
    assert [item["content"] for item in response.json()["items"]] == ["visible"]


def test_tag_filter_and_like_state(client, factory):
    author = factory.member("Dana Qi")
    token = factory.login(author)
    sailing = factory.post(author, published_at=factory.base_time, tags=["sailing", "log"], content="sailing entry")
    factory.post(author, published_at=factory.base_time + timedelta(minutes=1), tags=["harbour"], content="harbour entry")
    factory.like(sailing, author)
    factory.commit()

    filtered = client.get("/api/mini/posts", params={"tag": "sailing"}, headers={"X-Member-Token": token})
    assert filtered.status_code == 200
    items = filtered.json()["items"]
    assert [item["content"] for item in items] == ["sailing entry"]
    assert items[0]["liked_by_me"] is True
    assert items[0]["like_count"] == 0

    everything = client.get("/api/mini/posts", headers={"X-Member-Token": token})
    states = {item["content"]: item["liked_by_me"] for item in everything.json()["items"]}
    assert states == {"sailing entry": True, "harbour entry": False}


def test_entries_of_another_site_are_not_listed(client, factory):
    author = factory.member("Eli Tan")
    token = factory.login(author)
    factory.post(author, published_at=factory.base_time, content="home site")
    factory.post(author, published_at=factory.base_time, content="other site", site_id=uuid.uuid4())
    factory.commit()

    response = client.get("/api/mini/posts", headers={"X-Member-Token": token})
    assert [item["content"] for item in response.json()["items"]] == ["home site"]


def test_related_event_and_page_metadata(client, factory):
    author = factory.member("Fay Zhou")
    token = factory.login(author)
    factory.post(
        author,
        published_at=factory.base_time,
        content="regatta entry",
        event_title="Autumn Regatta Leg 2",
    )
    factory.commit()

    body = client.get("/api/mini/posts", headers={"X-Member-Token": token}).json()
    item = body["items"][0]
    assert body["page_size"] == 10
    assert item["related_event"]["title"] == "Autumn Regatta Leg 2"
    assert item["tags"] == ["sailing", "log"]
    assert item["status"] == "published"


def test_unknown_post_id_shape_is_422(client, factory):
    author = factory.member("Gus Han")
    token = factory.login(author)
    factory.commit()
    response = client.get("/api/mini/posts/not-a-uuid", headers={"X-Member-Token": token})
    assert response.status_code == 422
