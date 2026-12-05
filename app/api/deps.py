"""Request-scoped dependencies."""

from __future__ import annotations

from fastapi import Depends, Header

from app.errors import NeedAuth
from app.iam import Principal, StubIAM, get_iam


def get_principal(
    x_member_token: str | None = Header(default=None, alias="X-Member-Token"),
    iam: StubIAM = Depends(get_iam),
) -> Principal:
    if not x_member_token:
        raise NeedAuth("missing member token")
    principal = iam.resolve(x_member_token)
    if principal is None:
        raise NeedAuth("member token is not recognised")
    return principal
