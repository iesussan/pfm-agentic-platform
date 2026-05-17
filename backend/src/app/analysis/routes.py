"""HTTP routes del feature `analisis-pdf-bcp-visa@v0.1.0`.

Endpoints:
- `POST /analysis/{pdf_id}/run` — idempotente; lanza workflow async o devuelve
  estado cacheado/en-curso. Retry inteligente desde `failed`.
- `GET /analysis/{pdf_id}` — polling-friendly; devuelve status + payload si
  está completed.

Decisión D8 (spec): endpoints custom `/analysis/*` (NO el genérico
`/workflows/{name}`) por claridad de contrato HTTP y por ser owner-aware.

D2: el workflow corre como `BackgroundTask` de FastAPI. Solo se lanza si
- No existe row → status `pending`, retorna 202.
- O existía `failed` → reset a `running`, retorna 202. Retry inteligente
  reusa steps compatibles.
- Si existe `pending`/`running` → retorna 202 sin lanzar segundo workflow.
- Si existe `completed` → retorna 200 con payload cacheado.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from functools import lru_cache
from typing import Annotated

from azure.storage.blob.aio import BlobServiceClient
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    status,
)

from app.analysis.repository import MonthlyAnalysesRepo
from app.analysis.schemas import AnalysisDetail, AnalysisRunResponse
from app.analysis.workflow import AnalysisOrchestrator
from app.pdfs.repository import PdfsRepo
from framework.api.dependencies import CurrentUserDep
from framework.config import get_settings
from framework.utils.logging import get_logger
from workflows.monthly_analysis.models import MonthlyAnalysis


logger = get_logger()

router = APIRouter(prefix="/analysis", tags=["analysis"])


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _analyses_repo() -> MonthlyAnalysesRepo:
    settings = get_settings()
    if not settings.storage.postgres_dsn:
        raise RuntimeError("analysis requires [storage].postgres_dsn configurado")
    return MonthlyAnalysesRepo(settings.storage.postgres_dsn)


@lru_cache(maxsize=1)
def _pdfs_repo() -> PdfsRepo:
    settings = get_settings()
    if not settings.storage.postgres_dsn:
        raise RuntimeError("analysis requires [storage].postgres_dsn configurado")
    return PdfsRepo(settings.storage.postgres_dsn)


def _get_blob_client(request: Request) -> BlobServiceClient:
    client: BlobServiceClient | None = getattr(request.app.state, "blob_client", None)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="blob storage not available",
        )
    return client


def _get_foundry_client_mini(request: Request):
    """Cliente Foundry mini para Categorizer.

    En v0.1.0 el provider monta `foundry_client_mini` en startup. Si no
    está disponible, falla con 503 (feature degradado).
    """
    client = getattr(request.app.state, "foundry_client_mini", None)
    if client is None:
        # Fallback: probar foundry_client (full) por backward-compat
        client = getattr(request.app.state, "foundry_client", None)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="foundry client not available",
        )
    return client


BlobClientDep = Annotated[BlobServiceClient, Depends(_get_blob_client)]


def _orchestrator(request: Request) -> AnalysisOrchestrator:
    return AnalysisOrchestrator(
        analyses_repo=_analyses_repo(),
        pdfs_repo=_pdfs_repo(),
        blob_client=_get_blob_client(request),
        foundry_client=_get_foundry_client_mini(request),
        settings=get_settings(),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _new_workflow_run_id() -> str:
    return f"wf_{uuid.uuid4().hex[:12]}"


def _row_to_detail(row, include_payload: bool = True) -> AnalysisDetail:
    payload: MonthlyAnalysis | None = None
    if include_payload and row.payload:
        try:
            payload = MonthlyAnalysis.model_validate(row.payload)
        except Exception:  # noqa: BLE001
            logger.exception("failed to parse payload for analysis", analysis_id=row.id)
    return AnalysisDetail(
        analysis_id=row.id,
        pdf_id=row.pdf_id,
        workflow_run_id=row.workflow_run_id,
        status=row.status,
        started_at=row.started_at,
        completed_at=row.completed_at,
        error_message=row.error_message,
        payload=payload,
        steps=row.steps,
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@router.post(
    "/{pdf_id}/run",
    response_model=AnalysisRunResponse,
    summary="Lanza (o devuelve estado de) un análisis para un PDF",
)
async def run_analysis(
    pdf_id: str,
    user: CurrentUserDep,
    request: Request,
    background_tasks: BackgroundTasks,
) -> AnalysisRunResponse:
    """Idempotente por `(user_id, pdf_id)`.

    Estados de respuesta:
    - No existe row: crea (`pending`), lanza workflow, retorna **202** con
      `analysis_id` + `workflow_run_id`.
    - `pending` o `running`: retorna **202** con el estado actual SIN lanzar
      segundo workflow.
    - `completed`: retorna **200** con `payload` cacheado.
    - `failed`: retorna **202**, reset a `running`, lanza retry inteligente.
    """
    analyses = _analyses_repo()
    pdfs = _pdfs_repo()

    # Validar PDF existe y pertenece al usuario
    pdf_row = await asyncio.to_thread(pdfs.find_by_id, pdf_id, user.user_id)
    if pdf_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="pdf not found",
        )

    existing = await asyncio.to_thread(
        analyses.find_by_pdf, pdf_id, user.user_id
    )

    if existing is None:
        # Crear nueva row y lanzar workflow
        workflow_run_id = _new_workflow_run_id()
        row = await asyncio.to_thread(
            analyses.insert_pending,
            pdf_id=pdf_id,
            user_id=user.user_id,
            workflow_run_id=workflow_run_id,
        )
        orch = _orchestrator(request)
        background_tasks.add_task(
            orch.run,
            analysis_id=row.id,
            pdf_id=pdf_id,
            user_id=user.user_id,
            workflow_run_id=workflow_run_id,
        )
        logger.info(
            "analysis: POST /run dispatched new workflow",
            pdf_id=pdf_id,
            user_id=user.user_id,
            analysis_id=row.id,
            workflow_run_id=workflow_run_id,
            response_status=202,
        )
        request.scope["response_status"] = status.HTTP_202_ACCEPTED
        return AnalysisRunResponse(
            analysis_id=row.id,
            pdf_id=pdf_id,
            workflow_run_id=workflow_run_id,
            status="pending",
            started_at=row.started_at,
            cached=False,
        )

    if existing.status == "completed":
        payload = (
            MonthlyAnalysis.model_validate(existing.payload)
            if existing.payload
            else None
        )
        logger.info(
            "analysis: POST /run cache HIT (status=completed)",
            pdf_id=pdf_id,
            user_id=user.user_id,
            analysis_id=existing.id,
            workflow_run_id=existing.workflow_run_id,
            response_status=200,
        )
        return AnalysisRunResponse(
            analysis_id=existing.id,
            pdf_id=pdf_id,
            workflow_run_id=existing.workflow_run_id,
            status="completed",
            started_at=existing.started_at,
            cached=True,
            payload=payload,
        )

    if existing.status in ("pending", "running"):
        logger.info(
            "analysis: POST /run idempotent return (workflow in progress)",
            pdf_id=pdf_id,
            user_id=user.user_id,
            analysis_id=existing.id,
            workflow_run_id=existing.workflow_run_id,
            current_status=existing.status,
        )
        return AnalysisRunResponse(
            analysis_id=existing.id,
            pdf_id=pdf_id,
            workflow_run_id=existing.workflow_run_id,
            status=existing.status,
            started_at=existing.started_at,
            cached=False,
        )

    # status == "failed" → retry inteligente
    workflow_run_id = _new_workflow_run_id()
    orch = _orchestrator(request)
    background_tasks.add_task(
        orch.run,
        analysis_id=existing.id,
        pdf_id=pdf_id,
        user_id=user.user_id,
        workflow_run_id=workflow_run_id,
    )
    logger.info(
        "analysis: POST /run smart retry dispatched (status=failed)",
        pdf_id=pdf_id,
        user_id=user.user_id,
        analysis_id=existing.id,
        previous_workflow_run_id=existing.workflow_run_id,
        new_workflow_run_id=workflow_run_id,
        previous_error=(existing.error_message or "")[:200],
    )
    return AnalysisRunResponse(
        analysis_id=existing.id,
        pdf_id=pdf_id,
        workflow_run_id=workflow_run_id,
        status="running",
        started_at=existing.started_at,
        cached=False,
    )


@router.get(
    "/{pdf_id}",
    response_model=AnalysisDetail,
    summary="Obtiene el análisis de un PDF (estado + payload si completed)",
)
async def get_analysis(
    pdf_id: str,
    user: CurrentUserDep,
) -> AnalysisDetail:
    analyses = _analyses_repo()
    pdfs = _pdfs_repo()
    pdf_row = await asyncio.to_thread(pdfs.find_by_id, pdf_id, user.user_id)
    if pdf_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="pdf not found",
        )
    row = await asyncio.to_thread(analyses.find_by_pdf, pdf_id, user.user_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="analysis not found for this pdf",
        )
    return _row_to_detail(row)
