"""AC2: a ten entry page costs at most four statements, flat in page size."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from typing import Iterator

from sqlalchemy import event


@contextmanager
def capture_sql(engine) -> Iterator[list[str]]:
    statements: list[str] = []

    def _listener(conn, cursor, statement, parameters, context, executemany):
        statements.append(" ".join(statement.split()))

    event.listen(engine, "before_cursor_execute", _listener)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", _listener)


def _measure(client, engine, token: str, path: str, params: dict[str, str] | None = None):
    with capture_sql(engine) as statements:
        response = client.get(path, params=params or {}, headers={"X-Member-Token": token})
    assert response.status_code == 200, response.text
    body = response.json()
    rows = len(body["items"]) if "items" in body else 1
    return rows, statements


def test_statement_budget_is_flat_and_within_four(client, factory, engine, db_label, evidence):
    author = factory.member("Ava Chen")
    token = factory.login(author)
    posts = []
    for index in range(12):
        post = factory.post(
            author,
            published_at=factory.base_time + timedelta(minutes=index),
            tags=["sailing", "log"],
            like_count=1,
        )
        factory.image(post, sec_check_status="pass", sort_order=0)
        factory.image(post, sec_check_status="risky", sort_order=1)
        posts.append(post)
    factory.like(posts[0], author)
    factory.commit()

    cases: list[tuple[str, int, int, list[str]]] = []

    rows, statements = _measure(client, engine, token, "/api/mini/posts", {"scope": "all"})
    assert rows == 10
    cases.append(("list scope=all, 12 published entries", rows, len(statements), statements))
    page_statements = statements

    rows, statements = _measure(client, engine, token, "/api/mini/posts", {"scope": "all", "tag": "sailing"})
    assert rows == 10
    cases.append(("list scope=all with tag filter", rows, len(statements), statements))

    rows, statements = _measure(client, engine, token, "/api/mini/posts", {"scope": "mine"})
    assert rows == 10
    cases.append(("list scope=mine", rows, len(statements), statements))

    rows, statements = _measure(client, engine, token, f"/api/mini/posts/{posts[0].id}")
    cases.append(("detail of one entry", rows, len(statements), statements))

    for post in posts[2:]:
        post.deleted_at = factory.base_time
    factory.commit()

    rows, statements = _measure(client, engine, token, "/api/mini/posts", {"scope": "all"})
    assert rows == 2
    cases.append(("list scope=all, 2 published entries", rows, len(statements), statements))

    posts[1].deleted_at = factory.base_time
    factory.commit()

    rows, statements = _measure(client, engine, token, "/api/mini/posts", {"scope": "all"})
    assert rows == 1
    cases.append(("list scope=all, 1 published entry", rows, len(statements), statements))

    for label, rows, count, _ in cases:
        assert count <= 4, (label, count)
        assert count == 3, (label, count)

    flat_counts = {count for _, _, count, _ in cases}
    assert flat_counts == {3}

    joined_page_sql = " ".join(page_statements).lower()
    assert "from mini_posts" in joined_page_sql
    assert "from mini_post_images" in joined_page_sql
    assert "from mini_post_likes" in joined_page_sql
    for contact_column in ("phone", "email", "wechat"):
        assert contact_column not in joined_page_sql

    lines = [
        "AC2 statement budget, counted with a SQLAlchemy before_cursor_execute listener",
        "db: " + db_label,
        f"{'case':<42}{'rows':>6}{'statements':>12}{'budget':>8}{'ok':>5}",
    ]
    for label, rows, count, _ in cases:
        lines.append(f"{label:<42}{rows:>6}{count:>12}{4:>8}{'yes' if count <= 4 else 'NO':>5}")
    lines.append("")
    lines.append("statements issued for the ten entry page:")
    for index, statement in enumerate(page_statements, start=1):
        lines.append(f"{index:02d} {statement[:130]}")
    evidence("ac2-sql-budget.log", lines)
