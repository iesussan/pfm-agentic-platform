"""HTTP routes del feature `gestion-pdfs@v0.1.0`."""

from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import Annotated

from azure.storage.blob.aio import BlobServiceClient
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status

from app.pdfs.repository import PdfsRepo
from app.pdfs.schemas import PdfDetail, PdfDownloadUrl, PdfList
from app.pdfs.service import PdfsService
from framework.api.dependencies import CurrentUserDep
from framework.auth.current_user import CurrentUser
from framework.config import Settings, get_settings


router = APIRouter(prefix="/pdfs", tags=["pdfs"])


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _pdfs_repo() -> PdfsRepo:
    settings = get_settings()
    if not settings.storage.postgres_dsn:
        raise RuntimeError("pdfs requires [storage].postgres_dsn configurado")
    return PdfsRepo(settings.storage.postgres_dsn)


def _pdfs_service() -> PdfsService:
    return PdfsService(settings=get_settings(), repo=_pdfs_repo())


PdfsServiceDep = Annotated[PdfsService, Depends(_pdfs_service)]


def _get_blob_client(request: Request) -> BlobServiceClient:
    client: BlobServiceClient | None = getattr(request.app.state, "blob_client", None)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="blob storage not available",
        )
    return client


BlobClientDep = Annotated[BlobServiceClient, Depends(_get_blob_client)]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@router.post(
    "",
    response_model=PdfDetail,
    status_code=status.HTTP_200_OK,
    summary="Upload PDF estado de cuenta",
)
async def upload_pdf(
    user: CurrentUserDep,
    service: PdfsServiceDep,
    blob_client: BlobClientDep,
    file: UploadFile = File(..., description="PDF de estado de cuenta BCP Visa"),
) -> PdfDetail:
    """Sube un PDF. Valida MIME + magic bytes + tamaño, deduplica por SHA-256."""
    # service.upload_pdf es async (lee file + sube blob); el repo interno es sync
    # pero corre desde el mismo thread (FastAPI usa threadpool para handlers sync,
    # pero este es async → uso asyncio.to_thread para las llamadas psycopg sync).
    return await _run_upload(service, user, file, blob_client)


async def _run_upload(
    service: PdfsService,
    user: CurrentUser,
    file: UploadFile,
    blob_client: BlobServiceClient,
) -> PdfDetail:
    # Hash + blob upload son async; repo es sync → wrap en to_thread
    return await service.upload_pdf(
        user_id=user.user_id,
        file=file,
        blob_client=blob_client,
    )


@router.get(
    "",
    response_model=PdfList,
    summary="Listar PDFs del usuario",
)
async def list_pdfs(
    user: CurrentUserDep,
    service: PdfsServiceDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> PdfList:
    return await asyncio.to_thread(service.list_pdfs, user.user_id, limit, offset)


@router.get(
    "/{pdf_id}",
    response_model=PdfDetail,
    summary="Detalle de un PDF",
)
async def get_pdf(
    user: CurrentUserDep,
    service: PdfsServiceDep,
    pdf_id: str,
) -> PdfDetail:
    return await asyncio.to_thread(service.get_pdf, user.user_id, pdf_id)


@router.get(
    "/{pdf_id}/download",
    response_model=PdfDownloadUrl,
    summary="URL SAS para descarga directa",
)
async def get_download_url(
    user: CurrentUserDep,
    service: PdfsServiceDep,
    blob_client: BlobClientDep,
    pdf_id: str,
) -> PdfDownloadUrl:
    return await asyncio.to_thread(
        service.generate_download_url,
        user.user_id,
        pdf_id,
        blob_client,
        5,
    )


@router.delete(
    "/{pdf_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft-delete del PDF",
)
async def delete_pdf(
    user: CurrentUserDep,
    service: PdfsServiceDep,
    pdf_id: str,
) -> None:
    await asyncio.to_thread(service.delete_pdf, user.user_id, pdf_id)


# ---------------------------------------------------------------------------
# Test-only cleanup endpoint (qa-e2e@v0.1.0 T1.5)
#
# Gated en runtime: solo responde si [auth].resolver apunta al test_resolver.
# Cualquier otra config → 404 (como si no existiera).
#
# Ver ADR-003 §Endpoint test-only y FEATURES/qa-e2e/spec.md §3.10.
# ---------------------------------------------------------------------------
_TEST_RESOLVER_DOTTED = "framework.auth.test_resolver:resolve_test_user"


def _ensure_test_resolver_active() -> None:
    """Aborta con 404 si la config no apunta al test resolver."""
    if get_settings().auth.resolver != _TEST_RESOLVER_DOTTED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")


@router.post(
    "/_test/cleanup",
    status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False,
    summary="[TEST-ONLY] Hard-delete de PDFs + blobs del user actual",
)
async def cleanup_test_user(
    user: CurrentUserDep,
    blob_client: BlobClientDep,
) -> None:
    """Borra HARD todas las filas pdfs del user + sus blobs.

    Solo expuesto cuando `[auth].resolver` apunta al test_resolver. En cualquier
    otra config retorna 404 como si el endpoint no existiera.

    Usado por `qa-e2e/global-setup.ts` y `global-teardown.ts` para garantizar
    determinismo entre runs.
    """
    _ensure_test_resolver_active()

    repo = _pdfs_repo()
    settings = get_settings()
    container_name = settings.blob.container_pdfs

    # Borrado HARD en DB (RETURNING blob_paths para limpieza Blob)
    blob_paths = await asyncio.to_thread(repo.hard_delete_all_by_user, user.user_id)

    # Limpiar blobs (best-effort: si alguno ya no existe, continuar)
    container = blob_client.get_container_client(container_name)
    for path in blob_paths:
        try:
            blob = container.get_blob_client(path)
            await blob.delete_blob()
        except Exception:  # noqa: BLE001
            # Blob ya borrado o nunca existió — continuar limpieza
            pass
