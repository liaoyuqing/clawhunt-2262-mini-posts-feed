"""S2-IAM integration seam.

S2-IAM owns identity, roles and data scope. This service consumes a resolved
principal and never trusts a member id supplied by the client. While the
S2-IAM endpoint is unavailable the service runs with StubIAM, which resolves
opaque member tokens from the MINI_IAM_STUB_TOKENS environment variable
(a JSON object mapping token -> principal fields).

To connect the real service, replace get_iam() with a client that calls the
S2-IAM principal endpoint and keeps the resolve(token) -> Principal | None
contract; nothing else in this code base has to change.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import MutableMapping
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.config import get_settings


class Principal(BaseModel):
    """Resolved caller identity and data scope."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    member_id: UUID
    org_id: UUID
    site_id: UUID
    display_name: str = Field(default="")


class StubIAM:
    """Token -> principal map used until S2-IAM is reachable."""

    def __init__(self, tokens: MutableMapping[str, Principal] | None = None) -> None:
        self._tokens: MutableMapping[str, Principal] = tokens if tokens is not None else {}

    def resolve(self, token: str | None) -> Principal | None:
        if not token:
            return None
        return self._tokens.get(token)

    def register(self, token: str, principal: Principal) -> None:
        self._tokens[token] = principal

    @classmethod
    def from_environment(cls) -> "StubIAM":
        raw = get_settings().iam_stub_tokens.strip()
        if not raw:
            return cls()
        tokens: dict[str, Principal] = {}
        for token, payload in json.loads(raw).items():
            tokens[token] = Principal(**payload)
        return cls(tokens)


@lru_cache
def get_iam() -> StubIAM:
    return StubIAM.from_environment()
