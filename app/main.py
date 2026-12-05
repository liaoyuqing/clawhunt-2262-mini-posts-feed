"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import media, mini_posts
from app.errors import ApiError


async def _api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message},
    )


def create_app() -> FastAPI:
    app = FastAPI(
        title="Members space mini posts feed",
        version="1.0.0",
        description="Read API for the members mini program feed and entry detail.",
    )
    app.add_exception_handler(ApiError, _api_error_handler)
    app.include_router(mini_posts.router)
    app.include_router(media.router)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
