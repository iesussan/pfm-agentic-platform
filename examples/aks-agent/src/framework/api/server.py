"""FastAPI application factory.

``create_app()`` encapsulates all app construction — middleware, routers,
lifespan — so that tests can create isolated instances and docs are only
exposed in ``dev`` environments.
"""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from framework.api.routers import conversation_router, health_router
from framework.config import get_settings

# Load .env early so pydantic-settings & os.environ agree.
load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")


def create_app() -> FastAPI:
    """Application factory — builds a fully configured FastAPI instance."""
    from framework.core.bootstrap.lifespan import lifespan

    settings = get_settings()

    app = FastAPI(
        title=settings.app_title,
        version=settings.app_version,
        lifespan=lifespan,
        openapi_url="/openapi.json" if settings.is_dev else None,
        docs_url="/docs" if settings.is_dev else None,
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(conversation_router.router, prefix="/assistant")
    app.include_router(health_router.router)

    return app


# Module-level instance for ``uvicorn src.api.server:app``.
app = create_app()


def main() -> None:
    import uvicorn

    s = get_settings()
    uvicorn.run(app, host=s.api_host, port=s.api_port, log_level=s.log_level.lower())


if __name__ == "__main__":
    main()
