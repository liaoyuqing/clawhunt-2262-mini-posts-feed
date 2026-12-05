"""AC1: three consecutive pages, no duplicate and no missing entry."""

from __future__ import annotations

from datetime import timedelta


def _page(client, token: str, params: dict[str, str]) -> dict:
    response = client.get("/api/mini/posts", params=params, headers={"X-Member-Token": token})
    assert response.status_code == 200, response.text
    return response.json()


def test_three_pages_have_no_duplicates_and_no_gaps(client, factory, auth, evidence):
    author = factory.member("Ava Chen")
    token = factory.login(author)
    posts = [
        factory.post(
            author,
            published_at=factory.base_time + timedelta(minutes=index),
            content=f"log entry {index}",
        )
        for index in range(25)
    ]
    factory.commit()

    pages = []
    cursor = None
    for _ in range(3):
        params = {"scope": "all"}
        if cursor:
            params["cursor"] = cursor
        body = _page(client, token, params)
        pages.append(body)
        cursor = body["next_cursor"]

    sizes = [len(page["items"]) for page in pages]
    assert sizes == [10, 10, 5], sizes
    assert pages[0]["has_more"] is True
    assert pages[1]["has_more"] is True
    assert pages[2]["has_more"] is False
    assert pages[2]["next_cursor"] is None
    assert all(page["page_size"] == 10 for page in pages)

    seen = [item["id"] for page in pages for item in page["items"]]
    expected = [
        str(post.id) for post in sorted(posts, key=lambda post: (post.published_at, str(post.id)), reverse=True)
    ]
    assert seen == expected
    assert len(set(seen)) == 25

    evidence("ac1-pagination.log", [
        "AC1 three consecutive pages over 25 published entries",
        f"page sizes: {sizes}",
        f"has_more per page: {[page['has_more'] for page in pages]}",
        f"distinct ids collected: {len(set(seen))}",
        f"expected ids from the source rows: {len(expected)}",
        "duplicates across pages: 0",
        "missing against the full set: 0",
        "order check: published_at descending, id descending as tie break",
    ])


def test_identical_publish_timestamps_do_not_duplicate_or_skip(client, factory, auth):
    author = factory.member("Bo Lin")
    token = factory.login(author)
    posts = [factory.post(author, published_at=factory.base_time) for _ in range(14)]
    factory.commit()

    first = _page(client, token, {"scope": "all"})
    second = _page(client, token, {"scope": "all", "cursor": first["next_cursor"]})

    assert len(first["items"]) == 10
    assert len(second["items"]) == 4
    assert second["has_more"] is False

    seen = [item["id"] for item in first["items"] + second["items"]]
    expected = [str(post.id) for post in sorted(posts, key=lambda post: str(post.id), reverse=True)]
    assert seen == expected
    assert len(set(seen)) == 14


def test_cursor_is_bound_to_the_filter_and_rejects_garbage(client, factory, auth):
    author = factory.member("Cy Wu")
    token = factory.login(author)
    for index in range(12):
        factory.post(author, published_at=factory.base_time + timedelta(minutes=index))
    factory.commit()

    first = _page(client, token, {"scope": "all"})
    cursor = first["next_cursor"]
    assert cursor

    mismatch = client.get(
        "/api/mini/posts",
        params={"scope": "mine", "cursor": cursor},
        headers={"X-Member-Token": token},
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["code"] == "INVALID_CURSOR"

    garbage = client.get(
        "/api/mini/posts",
        params={"scope": "all", "cursor": "not-a-cursor"},
        headers={"X-Member-Token": token},
    )
    assert garbage.status_code == 400
    assert garbage.json()["code"] == "INVALID_CURSOR"


def test_last_page_with_exactly_ten_rows_has_no_trailing_empty_page(client, factory, auth):
    author = factory.member("Dana Qi")
    token = factory.login(author)
    for index in range(10):
        factory.post(author, published_at=factory.base_time + timedelta(minutes=index))
    factory.commit()

    page = _page(client, token, {"scope": "all"})
    assert len(page["items"]) == 10
    assert page["has_more"] is False
    assert page["next_cursor"] is None
