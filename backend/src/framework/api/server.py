"""FastAPI application factory.

`create_app()` encapsula toda la construcción — middleware, routers,
lifespan — para que tests creen instancias aisladas y los docs solo
estén expuestos en entornos no-prod.

OpenAPI 3.2.0 (released 2025-09-19): override `app.openapi` con custom
function que llama a `get_openapi(openapi_version="3.2.0", ...)`.
FastAPI 0.136 todavía emite 3.1.0 por default; este override declara 3.2.0
explícitamente y agrega los campos 3.2 que FastAPI no setea por sí mismo
(info.summary, info.contact, info.license).
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi

from framework.api.error_handlers import register_error_handlers
from framework.api.middleware.request_id import RequestIdMiddleware
from framework.api.routers import health_router, workflows_router
from framework.config import get_settings


def create_app() -> FastAPI:
    """Factory — construye una instancia FastAPI completamente configurada."""
    from app.analysis import routes as analysis_routes
    from app.auth import router as auth_router
    from app.pdfs import router as pdfs_router
    from framework.core.bootstrap.lifespan import lifespan

    settings = get_settings()

    app = FastAPI(
        title=settings.app.title,
        version=settings.app.version,
        lifespan=lifespan,
        openapi_url="/openapi.json" if settings.app.is_local or settings.app.environment == "dev" else None,
        docs_url="/docs" if settings.app.is_local or settings.app.environment == "dev" else None,
        redoc_url=None,
    )

    # Override OpenAPI generator → declara 3.2.0 explícitamente.
    def custom_openapi() -> dict:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=settings.app.title,
            version=settings.app.version,
            summary="miluca PFM agéntico — backend FastAPI + MAF 1.2.2",
            description=(
                "API del backend miluca: workflows agénticos sobre estados de cuenta, "
                "auth OAuth federación pura (Modelo A), Foundry MI."
            ),
            openapi_version="3.2.0",
            routes=app.routes,
            contact={"name": "miluca", "url": "https://miluca.pe"},
            license_info={"name": "Proprietary"},
        )
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Request-id middleware: bindea correlation_id a structlog contextvars,
    # propaga X-Request-Id en response. Debe montarse antes de los routers.
    app.add_middleware(RequestIdMiddleware)

    # Handlers globales: convierten AppError / HTTPException /
    # RequestValidationError / Exception en envelope canónico con correlation_id.
    register_error_handlers(app)

    app.include_router(health_router.router)
    app.include_router(workflows_router.router)
    app.include_router(auth_router)
    app.include_router(pdfs_router)
    app.include_router(analysis_routes.router)

    return app


def log_mounted_features(app: FastAPI) -> None:
    """Imprime un resumen de features de aplicación montados sobre el framework.

    Llamado desde el lifespan post startup, NO desde `create_app()` para que
    el log respete el orden: bootstrap → providers → startup complete → features.

    Visibilidad para devs: el WorkflowProvider solo loguea workflows expuestos
    via `/workflows/{name}` (decisión D8 de analisis-pdf-bcp-visa). Los features
    con endpoints custom no aparecen en ese log, pero sí están activos.
    """
    from framework.utils.logging import get_logger

    logger = get_logger()

    feature_routes: dict[str, set[str]] = {}
    for route in app.routes:
        path = getattr(route, "path", None)
        if not path:
            continue
        if path.startswith(("/openapi", "/docs", "/redoc")):
            continue
        prefix = "/" + path.split("/", 2)[1] if path.startswith("/") and len(path) > 1 else path
        feature_routes.setdefault(prefix, set()).add(path)

    feature_map = {
        "/auth": "app.auth (auth-oauth)",
        "/pdfs": "app.pdfs (gestion-pdfs)",
        "/analysis": "app.analysis (analisis-pdf-bcp-visa)",
    }
    for prefix, feature_name in feature_map.items():
        if prefix in feature_routes:
            logger.info(
                "feature mounted",
                feature=feature_name,
                prefix=prefix,
                routes=len(feature_routes[prefix]),
            )


# Module-level instance for `uvicorn framework.api.server:app`.
app = create_app()
