"""Domain errors rendered as stable machine-readable JSON bodies."""

from __future__ import annotations


class ApiError(Exception):
    status_code = 500
    code = "INTERNAL_ERROR"

    def __init__(self, message: str, *, status_code: int | None = None, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code


class NeedAuth(ApiError):
    status_code = 403
    code = "NEED_AUTH"

    def __init__(self, message: str = "member authentication is required") -> None:
        super().__init__(message)


class PostNotFound(ApiError):
    status_code = 404
    code = "POST_NOT_FOUND"

    def __init__(self, message: str = "post not found") -> None:
        super().__init__(message)


class BadCursor(ApiError):
    status_code = 400
    code = "INVALID_CURSOR"
