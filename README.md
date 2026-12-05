# Mini posts feed and entry detail API

Read-only HTTP API for the members mini program: a cursor paginated feed of
published entries and the detail of a single entry, both scoped to the caller's
organization and site.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/mini/posts` | Feed page. Query: `scope` (`all` or `mine`), `tag`, `cursor`. |
| GET | `/api/mini/posts/{post_id}` | One entry. Large image variant. |
| GET | `/media/mini-posts/{post_id}/{image_id}/{variant}.png` | Signed media link target. |
| GET | `/healthz` | Liveness probe. |

`scope=all` lists the caller's site entries that are `published`, not soft deleted,
ordered by `published_at` descending. `scope=mine` lists every entry the caller
authored, whatever its status, so a pending or rejected entry is visible to its
author together with its `review_reason`.

Every response carries the stable error body `{"code": ..., "message": ...}`:
`NEED_AUTH` (403), `POST_NOT_FOUND` (404), `INVALID_CURSOR` (400),
`INVALID_SIGNATURE` (403).

## Authentication

Callers present an opaque member token in the `X-Member-Token` header. The token
is resolved to a `Principal` carrying `member_id`, `org_id` and `site_id`; the
client never sends a member id itself. A missing or unknown token is answered with
403 `NEED_AUTH`. See [app/iam.py](app/iam.py) for the S2-IAM integration seam.

## Cursor pagination contract

The feed is keyset paginated, never offset paginated, so concurrent inserts cannot
duplicate or skip a row.

* Page size is 10 rows. The query asks for 11 rows and drops the extra one, which
  tells `has_more` apart from a full last page without a second count query.
* The sort key is `published_at` for `scope=all` and `created_at` for `scope=mine`
  (a draft may not have a publish time yet), always paired with `id` as the
  tiebreaker: `ORDER BY sort_at DESC, id DESC`.
* The next page predicate is `sort_at < cursor.t OR (sort_at = cursor.t AND id < cursor.i)`.
* The cursor is `c1.` followed by unpadded base64url of a compact JSON object
  `{"v":1,"t":"utc iso","i":"uuid","f":"fingerprint"}`.
* The fingerprint is the first 12 hex characters of a SHA-256 over the filter
  parts (scope, tag, org, site) joined by an ASCII unit separator; member identity
  is deliberately not part of it, because the statement itself is already scoped
  to the caller and a cursor reused by another member can only page that member's
  own rows. A cursor
  minted for a different filter, a malformed payload or an unsupported version is
  rejected with 400 `INVALID_CURSOR` instead of silently returning wrong rows.
* `next_cursor` is null on the last page; a last page with exactly ten rows does
  not emit a trailing empty page.

## Author card whitelist

The author card is a closed Pydantic model (`extra="forbid"`) with six fields:

| Field | Type | Note |
| --- | --- | --- |
| `member_id` | UUID | author id |
| `nickname` | string | display name |
| `avatar_url` | string or null | avatar |
| `company_name` | string or null | company |
| `job_title` | string or null | job title |
| `is_certified` | bool | certified member badge |

The card is identical for the author and for every other viewer: no viewer ever
receives a phone number, an email address or a wechat id. The restriction is
enforced twice: the SQL statement selects the whitelisted author columns only, so
the contact columns are never loaded from the database, and the response model
forbids any extra key. `app/schemas.py` also ships `walk_keys()` and
`assert_no_contact_keys()`, used by the tests to scan a whole payload recursively.

## Images and signed URLs

Images are filtered in the database: only `sec_check_status = pass` rows of a
non-deleted image are selected, so a `risky` or `pending` image never reaches the
serialiser. Every image entry is `{url, width, height, variant}`.

* The feed returns the `thumb` variant (max width 480), the detail returns the
  `large` variant (max width 1600). Both scale down preserving the aspect ratio
  and never upscale a smaller image.
* The URL is `/media/mini-posts/{post}/{image}/{variant}.png?exp=...&sig=...`.
* `exp` is a unix expiry one hour after the link is minted (`MINI_IMAGE_URL_TTL_SECONDS`,
  clamped to 60..86400). `sig` is the first 40 hex characters of
  `HMAC-SHA256(secret, post:image:variant:exp)`, so the signature binds the image
  to its variant and to the expiry and cannot be replayed for another variant.
  An expired or altered link is answered with 403 `INVALID_SIGNATURE`.
* `MINI_MEDIA_PUBLIC_BASE_URL` optionally prefixes the path with a CDN origin.

## Statement budget

A page issues three statements, whatever the number of rows returned:

1. the page of entries, one statement that left joins the related event and
   aliases the author profile, selecting whitelisted columns only;
2. the images of the page, `WHERE post_id IN (...)` and already filtered on the
   security check status;
3. the caller's likes over the same ids, `WHERE post_id IN (...)` and
   `member_id = caller`, which fills `liked_by_me` for the whole page at once.

`like_count` is a counter column on the entry, so it needs no statement, and the
like state of the page is a single batched query rather than one query per row
(no N+1). `tests/test_ac2_sql_budget.py` counts statements with a SQLAlchemy
`before_cursor_execute` listener and asserts the same count for 1, 2 and 10 rows.

## Configuration

All settings come from environment variables prefixed with `MINI_` (see
[app/config.py](app/config.py)); no secret is stored in the repository.

| Variable | Default | Purpose |
| --- | --- | --- |
| `MINI_DATABASE_URL` | sqlite file next to the app | SQLAlchemy URL |
| `MINI_IMAGE_SIGNING_SECRET` | development value | HMAC key, at least 16 chars |
| `MINI_IMAGE_URL_TTL_SECONDS` | 3600 | signed link lifetime |
| `MINI_MEDIA_PUBLIC_BASE_URL` | empty | optional media origin |
| `MINI_THUMB_MAX_WIDTH` | 480 | feed image width cap |
| `MINI_LARGE_MAX_WIDTH` | 1600 | detail image width cap |
| `MINI_IAM_STUB_TOKENS` | empty | JSON map token to principal, stub only |

## S2-IAM integration points

S2-IAM is not reachable from this environment, so identity is a stub:
`app/iam.py::StubIAM` resolves a token to a `Principal` from the
`MINI_IAM_STUB_TOKENS` JSON object, and `app/iam.py::get_iam()` is the seam.
Two integration points have to be rewired for production:

1. `get_iam()` returns the real S2-IAM client, which must keep the
   `resolve(token) -> Principal | None` contract and must return the member's
   `org_id` and `site_id` (the data scope is taken from the principal, never from
   the request).
2. `app/api/deps.py::get_principal` keeps reading `X-Member-Token`; if the gateway
   forwards a signed session instead, only this dependency changes, because every
   endpoint depends on the resolved principal rather than on the header.

Media handling is likewise stubbed: `app/api/media.py` validates the signature and
returns a one pixel PNG placeholder instead of streaming from object storage. In
production the handler signs the same way and redirects to the storage origin or
serves the resized object.

## Running the tests

```
python -m venv .venv
./.venv/Scripts/activate        # Windows; on POSIX use .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

The suite defaults to SQLite in a temporary directory. Point `TEST_DATABASE_URL`
at a PostgreSQL 16 database to run the same suite there, and set the
`TEST_PG_ADMIN_URL` variable to also run `tests/test_migration_pg.py`, which
applies the Alembic migration and compares the resulting schema with the model
metadata. That migration test is skipped when `TEST_PG_ADMIN_URL` is unset.

| Test file | Acceptance criterion |
| --- | --- |
| `tests/test_ac1_pagination.py` | three consecutive pages, no duplicate and no gap |
| `tests/test_ac2_sql_budget.py` | statement count for 1, 2 and 10 rows |
| `tests/test_ac3_image_sec_filter.py` | risky and pending images hidden, signed link TTL and tamper proof |
| `tests/test_ac4_detail_404.py` | other members' pending or rejected entries are 404 |
| `tests/test_ac5_author_whitelist.py` | recursive scan finds no contact key |
| `tests/test_contract.py` | auth, scope, tag, like state, site isolation, page metadata |

Runs that produced the evidence logs committed under `docs/checks/` were executed
with `EVIDENCE_DIR=docs/checks`; every log is written by the test itself, so it can
be regenerated by rerunning the suite.

## Layout

```
app/           application factory, config, models, error types
app/api/       routers and request dependencies
app/services/  feed and detail queries
alembic/       schema migration
tests/         acceptance and contract tests
docs/checks/   evidence logs written by the tests
```

## Operations

`alembic upgrade head` creates the schema; `GET /healthz` answers 200 once the
process is up. The API is read only: it never writes to the feed tables and never
increments `like_count`.
