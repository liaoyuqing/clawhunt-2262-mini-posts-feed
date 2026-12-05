"""AC3: images whose sec_check_status is not pass never reach the response."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from uuid import UUID

from app.signing import build_media_url, verify_media_url


def test_only_pass_images_are_serialised(client, factory, auth, evidence):
    author = factory.member("Ava Chen")
    token = factory.login(author)
    post = factory.post(author, published_at=factory.base_time, tags=["sailing"])
    first_pass = factory.image(post, sec_check_status="pass", width=1200, height=800, sort_order=0)
    second_pass = factory.image(post, sec_check_status="pass", width=900, height=1200, sort_order=1)
    risky = factory.image(post, sec_check_status="risky", width=1200, height=800, sort_order=2)
    pending = factory.image(post, sec_check_status="pending", width=1200, height=800, sort_order=3)
    factory.commit()

    listing = client.get("/api/mini/posts", headers={"X-Member-Token": token})
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert len(items) == 1
    images = items[0]["images"]
    assert len(images) == 2

    detail = client.get(f"/api/mini/posts/{post.id}", headers={"X-Member-Token": token})
    assert detail.status_code == 200
    detail_images = detail.json()["images"]
    assert len(detail_images) == 2

    body = listing.text + detail.text
    for hidden in (risky, pending):
        assert str(hidden.id) not in body
        assert hidden.storage_key not in body
    for shown in (first_pass, second_pass):
        assert str(shown.id) in body

    variants = {image["variant"] for image in images}
    assert variants == {"thumb"}
    assert {image["variant"] for image in detail_images} == {"large"}

    thumb = images[0]
    assert (thumb["width"], thumb["height"]) == (480, 320)
    large = detail_images[0]
    assert (large["width"], large["height"]) == (1200, 800)

    evidence("ac3-image-sec-filter.log", [
        "AC3 image visibility filter",
        "seeded images: pass=2 risky=1 pending=1",
        f"listing images returned: {len(images)}",
        f"detail images returned: {len(detail_images)}",
        f"risky image id present in any body: {str(risky.id) in body}",
        f"pending image id present in any body: {str(pending.id) in body}",
        f"thumb spec of a 1200x800 source: {thumb['width']}x{thumb['height']}",
        f"large spec of a 1200x800 source: {large['width']}x{large['height']}",
    ])


def test_signed_url_is_one_hour_and_tamper_proof(client, factory, auth, evidence):
    author = factory.member("Bo Lin")
    token = factory.login(author)
    post = factory.post(author, published_at=factory.base_time)
    image = factory.image(post, sec_check_status="pass")
    factory.commit()

    before = datetime.now(timezone.utc)
    listed = client.get("/api/mini/posts", headers={"X-Member-Token": token})
    url = listed.json()["items"][0]["images"][0]["url"]
    after = datetime.now(timezone.utc)

    parsed = urlparse(url)
    parts = [segment for segment in parsed.path.split("/") if segment]
    assert parts[:2] == ["media", "mini-posts"]
    assert parts[2] == str(post.id)
    assert parts[3] == str(image.id)
    assert parts[4] == "thumb.png"

    query = parse_qs(parsed.query)
    expires_at = int(query["exp"][0])
    signature = query["sig"][0]

    ttl_low = int((before + timedelta(seconds=3540)).timestamp())
    ttl_high = int((after + timedelta(seconds=3660)).timestamp())
    assert ttl_low <= expires_at <= ttl_high

    assert verify_media_url(post.id, image.id, "thumb", expires_at, signature) is True
    assert verify_media_url(post.id, image.id, "large", expires_at, signature) is False
    assert verify_media_url(post.id, image.id, "thumb", expires_at + 1, signature) is False
    tampered = signature[:-1] + ("0" if signature[-1] != "0" else "1")
    assert verify_media_url(post.id, image.id, "thumb", expires_at, tampered) is False

    served = client.get(url)
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/png")

    rejected = client.get(url.replace(signature, tampered))
    assert rejected.status_code == 403
    assert rejected.json()["code"] == "INVALID_SIGNATURE"

    expired_url, _ = build_media_url(post.id, image.id, "thumb", issued_at=before - timedelta(hours=2))
    expired = client.get(expired_url)
    assert expired.status_code == 403

    evidence("ac3-signed-url.log", [
        "AC3 signed media URL",
        f"url path segments: {parts[:5]}",
        f"ttl seconds between issue and expiry: {expires_at - int(before.timestamp())}",
        "valid signature served: 200 image/png",
        "tampered signature: 403 INVALID_SIGNATURE",
        "expired signature: 403 INVALID_SIGNATURE",
        "variant substitution (thumb signature on large): rejected",
    ])
