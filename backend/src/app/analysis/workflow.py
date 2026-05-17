"""Workflow orquestador para análisis de PDFs BCP Visa — v0.1.0.

Vertical slim: 2 nodos secuenciales (Extractor → Categorizer) con
checkpoints livianos por nodo en `monthly_analyses.steps` (D2).

**Retry inteligente (D2)**: si una corrida previa quedó en `failed`, el
orquestador re-evalúa cada nodo:

1. ¿`steps.<nodo>.status == "completed"`?
2. ¿`steps.<nodo>.model_version` coincide con la versión actual?
3. ¿`steps.<nodo>.prompt_version` coincide con la versión actual?
4. ¿`steps.<nodo>.input_hash` coincide con el input actual?

Si todos los checks pasan → se reusa `output` sin re-ejecutar. Si alguno
falla → se re-ejecuta y se actualiza `steps.<nodo>`.

Toda la persistencia es **sync via `asyncio.to_thread`** porque el repo usa
psycopg sync. La parte de IO (blob download, Foundry call) sí es async.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from azure.storage.blob.aio import BlobServiceClient

from app.analysis.repository import MonthlyAnalysesRepo, MonthlyAnalysisRow
from app.pdfs.repository import PdfsRepo
from framework.config import Settings
from framework.utils.logging import get_logger
from workflows.monthly_analysis.categorizer import (
    PROMPT_VERSION as CATEGORIZER_PROMPT_VERSION,
    categorize_transactions,
)
from workflows.monthly_analysis.extractor import extract as extract_pdf
from workflows.monthly_analysis.models import (
    AnalysisSummary,
    CategoriaL1,
    CategorizedTransactions,
    CategorySpend,
    ExtractedStatement,
    MonthlyAnalysis,
    RawTransaction,
    Transaction,
)


logger = get_logger()


EXTRACTOR_VERSION = "extractor-bcp-visa@1.0.0"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _hash_input(data: Any) -> str:
    """Hash determinista de inputs (para input_hash de checkpoints)."""
    canonical = json.dumps(data, sort_keys=True, default=str, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _serialize_extracted(ext: ExtractedStatement) -> dict[str, Any]:
    return json.loads(ext.model_dump_json())


def _deserialize_extracted(data: dict[str, Any]) -> ExtractedStatement:
    return ExtractedStatement.model_validate(data)


def _serialize_categorized(cat: CategorizedTransactions) -> dict[str, Any]:
    return json.loads(cat.model_dump_json())


def _deserialize_categorized(data: dict[str, Any]) -> CategorizedTransactions:
    return CategorizedTransactions.model_validate(data)


def _can_reuse_step(
    step: dict[str, Any],
    *,
    current_model_version: Optional[str],
    current_prompt_version: Optional[str],
    current_input_hash: str,
) -> bool:
    """D2 retry: ¿podemos reusar este checkpoint?"""
    if step.get("status") != "completed":
        return False
    if step.get("model_version") != current_model_version:
        return False
    if step.get("prompt_version") != current_prompt_version:
        return False
    if step.get("input_hash") != current_input_hash:
        return False
    return "output" in step


# ---------------------------------------------------------------------------
# Summary cálculo (no LLM)
# ---------------------------------------------------------------------------
def _build_summary(categorized: CategorizedTransactions) -> AnalysisSummary:
    """Calcula totales por categoría L1 y moneda — agregación pura."""
    txs = [tx for tx in categorized.transactions if tx.tipo_operacion == "CONSUMO"]

    total_pen = sum((tx.monto for tx in txs if tx.currency == "PEN"), Decimal("0"))
    total_usd = sum((tx.monto for tx in txs if tx.currency == "USD"), Decimal("0"))

    by_cat: dict[CategoriaL1, list[Transaction]] = {}
    for tx in txs:
        by_cat.setdefault(tx.categoria_l1, []).append(tx)

    category_spends: list[CategorySpend] = []
    for cat, items in by_cat.items():
        cat_pen = sum((t.monto for t in items if t.currency == "PEN"), Decimal("0"))
        cat_usd = sum((t.monto for t in items if t.currency == "USD"), Decimal("0"))
        # Porcentaje calculado sobre la moneda dominante (PEN si hay PEN > 0, sino USD)
        if total_pen > 0:
            pct = (cat_pen / total_pen * 100) if cat_pen > 0 else Decimal("0")
        elif total_usd > 0:
            pct = (cat_usd / total_usd * 100) if cat_usd > 0 else Decimal("0")
        else:
            pct = Decimal("0")
        category_spends.append(
            CategorySpend(
                categoria_l1=cat,
                total_soles=cat_pen.quantize(Decimal("0.01")),
                total_usd=cat_usd.quantize(Decimal("0.01")),
                n_transactions=len(items),
                percentage=pct.quantize(Decimal("0.01")),
            )
        )
    # Orden estable: desc por total_soles
    category_spends.sort(key=lambda c: c.total_soles, reverse=True)

    return AnalysisSummary(
        total_transactions=len(categorized.transactions),
        total_consumo_soles=total_pen.quantize(Decimal("0.01")),
        total_consumo_usd=total_usd.quantize(Decimal("0.01")),
        by_category_l1=category_spends,
        period_start=categorized.header.period_start,
        period_end=categorized.header.period_end,
    )


# ---------------------------------------------------------------------------
# Blob download
# ---------------------------------------------------------------------------
async def _download_pdf_bytes(
    blob_client: BlobServiceClient, container: str, blob_path: str
) -> bytes:
    container_client = blob_client.get_container_client(container)
    blob = container_client.get_blob_client(blob_path)
    downloader = await blob.download_blob()
    return await downloader.readall()


# ---------------------------------------------------------------------------
# Orquestador principal
# ---------------------------------------------------------------------------
class AnalysisOrchestrator:
    """Coordina los 2 nodos del workflow + persistencia + retry inteligente."""

    def __init__(
        self,
        *,
        analyses_repo: MonthlyAnalysesRepo,
        pdfs_repo: PdfsRepo,
        blob_client: BlobServiceClient,
        foundry_client: Any,
        settings: Settings,
    ) -> None:
        self._analyses_repo = analyses_repo
        self._pdfs_repo = pdfs_repo
        self._blob_client = blob_client
        self._foundry_client = foundry_client
        self._settings = settings

    async def run(
        self,
        *,
        analysis_id: str,
        pdf_id: str,
        user_id: str,
        workflow_run_id: str,
    ) -> None:
        """Ejecuta el workflow completo. Persiste resultado en DB.

        En caso de fallo, persiste `status=failed` con error_message y NO
        re-lanza la excepción (background task no debe matar el worker).
        """
        wf_t0 = time.perf_counter()
        log = logger.bind(
            workflow="monthly_analysis",
            analysis_id=analysis_id,
            pdf_id=pdf_id,
            user_id=user_id,
            workflow_run_id=workflow_run_id,
        )
        log.info("analysis: workflow started")

        try:
            await asyncio.to_thread(
                self._analyses_repo.mark_running,
                analysis_id=analysis_id,
                user_id=user_id,
                workflow_run_id=workflow_run_id,
            )
            log.info("analysis: status=running persisted")

            row = await asyncio.to_thread(
                self._analyses_repo.find_by_pdf, pdf_id, user_id
            )
            if row is None:
                raise RuntimeError(f"analysis row no encontrada para pdf={pdf_id}")

            # ── Paso 1: descarga del PDF ──
            pdf_row = await asyncio.to_thread(
                self._pdfs_repo.find_by_id, pdf_id, user_id
            )
            if pdf_row is None:
                raise RuntimeError(f"pdf no encontrado: {pdf_id}")

            blob_path = pdf_row.blob_path
            container = self._settings.blob.container_pdfs
            t0 = time.perf_counter()
            log.info(
                "analysis: downloading pdf",
                blob_path=blob_path,
                container=container,
                size_bytes=pdf_row.size_bytes,
            )
            pdf_bytes = await _download_pdf_bytes(
                self._blob_client, container, blob_path
            )
            log.info(
                "analysis: pdf downloaded",
                size_bytes=len(pdf_bytes),
                elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
            )

            # ── Nodo 1: Extractor ──
            extractor_input_hash = _hash_input(
                {"pdf_id": pdf_id, "blob_sha": pdf_row.sha256}
            )
            extracted = await self._run_extractor(
                row,
                pdf_bytes=pdf_bytes,
                input_hash=extractor_input_hash,
                log=log,
            )

            # ── Nodo 2: Categorizer ──
            categorizer_input_hash = _hash_input(
                {"transactions": [tx.model_dump(mode="json") for tx in extracted.transactions]}
            )
            categorized = await self._run_categorizer(
                row,
                extracted=extracted,
                input_hash=categorizer_input_hash,
                log=log,
            )

            # ── Paso 3: Summary + persistencia final ──
            t0 = time.perf_counter()
            summary = _build_summary(categorized)
            monthly = MonthlyAnalysis(
                header=categorized.header,
                transactions=categorized.transactions,
                summary=summary,
                generated_at=datetime.now(timezone.utc),
                model_versions={
                    "extractor": EXTRACTOR_VERSION,
                    "categorizer": self._settings.foundry.deployment_mini,
                },
                prompt_versions={
                    "categorizer": CATEGORIZER_PROMPT_VERSION,
                },
            )

            await asyncio.to_thread(
                self._analyses_repo.mark_completed,
                analysis_id=analysis_id,
                user_id=user_id,
                payload=json.loads(monthly.model_dump_json()),
                model_versions=monthly.model_versions,
                prompt_versions=monthly.prompt_versions,
            )
            log.info(
                "analysis: persisted completed",
                persist_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
            log.info(
                "analysis: workflow completed",
                n_transactions=len(monthly.transactions),
                total_consumo_pen=str(summary.total_consumo_soles),
                total_consumo_usd=str(summary.total_consumo_usd),
                n_categories=len(summary.by_category_l1),
                total_elapsed_ms=round((time.perf_counter() - wf_t0) * 1000, 1),
            )

        except Exception as exc:  # noqa: BLE001
            log.error(
                "analysis: workflow failed",
                error_type=type(exc).__name__,
                error=str(exc),
                total_elapsed_ms=round((time.perf_counter() - wf_t0) * 1000, 1),
                exc_info=True,
            )
            try:
                await asyncio.to_thread(
                    self._analyses_repo.mark_failed,
                    analysis_id=analysis_id,
                    user_id=user_id,
                    error_message=f"{type(exc).__name__}: {exc}",
                )
                log.info("analysis: status=failed persisted")
            except Exception:
                log.exception("analysis: failed to persist failure state")

    # ------------------------------------------------------------------
    # Nodos individuales con checkpoint
    # ------------------------------------------------------------------
    async def _run_extractor(
        self,
        row: MonthlyAnalysisRow,
        *,
        pdf_bytes: bytes,
        input_hash: str,
        log: Any = None,
    ) -> ExtractedStatement:
        log = log or logger
        step = row.steps.get("extractor", {})
        if _can_reuse_step(
            step,
            current_model_version=EXTRACTOR_VERSION,
            current_prompt_version=None,
            current_input_hash=input_hash,
        ):
            log.info(
                "analysis: extractor reusing checkpoint (cache HIT)",
                node="extractor",
                model_version=EXTRACTOR_VERSION,
                input_hash=input_hash,
            )
            return _deserialize_extracted(step["output"])

        log.info(
            "analysis: extractor starting",
            node="extractor",
            model_version=EXTRACTOR_VERSION,
            input_hash=input_hash,
            pdf_size_bytes=len(pdf_bytes),
        )
        started_at = _utcnow_iso()
        t0 = time.perf_counter()
        await asyncio.to_thread(
            self._analyses_repo.update_step,
            analysis_id=row.id,
            user_id=row.user_id,
            node="extractor",
            step_data={
                "status": "running",
                "started_at": started_at,
                "model_version": EXTRACTOR_VERSION,
                "prompt_version": None,
                "input_hash": input_hash,
            },
        )

        try:
            extracted = await asyncio.to_thread(extract_pdf, pdf_bytes)
        except Exception as exc:
            log.error(
                "analysis: extractor FAILED",
                node="extractor",
                error_type=type(exc).__name__,
                error=str(exc),
                elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
            await asyncio.to_thread(
                self._analyses_repo.update_step,
                analysis_id=row.id,
                user_id=row.user_id,
                node="extractor",
                step_data={
                    "status": "failed",
                    "started_at": started_at,
                    "model_version": EXTRACTOR_VERSION,
                    "prompt_version": None,
                    "input_hash": input_hash,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            raise

        await asyncio.to_thread(
            self._analyses_repo.update_step,
            analysis_id=row.id,
            user_id=row.user_id,
            node="extractor",
            step_data={
                "status": "completed",
                "started_at": started_at,
                "completed_at": _utcnow_iso(),
                "model_version": EXTRACTOR_VERSION,
                "prompt_version": None,
                "input_hash": input_hash,
                "output": _serialize_extracted(extracted),
            },
        )
        log.info(
            "analysis: extractor completed",
            node="extractor",
            n_transactions=len(extracted.transactions),
            card_last4=extracted.header.card_last4,
            period_start=str(extracted.header.period_start),
            period_end=str(extracted.header.period_end),
            elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
        return extracted

    async def _run_categorizer(
        self,
        row: MonthlyAnalysisRow,
        *,
        extracted: ExtractedStatement,
        input_hash: str,
        log: Any = None,
    ) -> CategorizedTransactions:
        log = log or logger
        # Refrescamos row para tener el step actualizado del extractor
        refreshed = await asyncio.to_thread(
            self._analyses_repo.find_by_pdf, row.pdf_id, row.user_id
        )
        if refreshed is not None:
            row = refreshed

        deployment = self._settings.foundry.deployment_mini
        step = row.steps.get("categorizer", {})
        if _can_reuse_step(
            step,
            current_model_version=deployment,
            current_prompt_version=CATEGORIZER_PROMPT_VERSION,
            current_input_hash=input_hash,
        ):
            log.info(
                "analysis: categorizer reusing checkpoint (cache HIT)",
                node="categorizer",
                model_version=deployment,
                prompt_version=CATEGORIZER_PROMPT_VERSION,
                input_hash=input_hash,
            )
            return _deserialize_categorized(step["output"])

        log.info(
            "analysis: categorizer starting (Foundry LLM call)",
            node="categorizer",
            model_version=deployment,
            prompt_version=CATEGORIZER_PROMPT_VERSION,
            input_hash=input_hash,
            n_transactions_input=len(extracted.transactions),
        )

        started_at = _utcnow_iso()
        t0 = time.perf_counter()
        await asyncio.to_thread(
            self._analyses_repo.update_step,
            analysis_id=row.id,
            user_id=row.user_id,
            node="categorizer",
            step_data={
                "status": "running",
                "started_at": started_at,
                "model_version": deployment,
                "prompt_version": CATEGORIZER_PROMPT_VERSION,
                "input_hash": input_hash,
            },
        )

        try:
            enriched_txs, _meta = await categorize_transactions(
                self._foundry_client,
                list(extracted.transactions),
                model_deployment=deployment,
            )
        except Exception as exc:
            log.error(
                "analysis: categorizer FAILED",
                node="categorizer",
                error_type=type(exc).__name__,
                error=str(exc),
                elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
            await asyncio.to_thread(
                self._analyses_repo.update_step,
                analysis_id=row.id,
                user_id=row.user_id,
                node="categorizer",
                step_data={
                    "status": "failed",
                    "started_at": started_at,
                    "model_version": deployment,
                    "prompt_version": CATEGORIZER_PROMPT_VERSION,
                    "input_hash": input_hash,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            raise

        categorized = CategorizedTransactions(
            header=extracted.header,
            transactions=enriched_txs,
        )

        await asyncio.to_thread(
            self._analyses_repo.update_step,
            analysis_id=row.id,
            user_id=row.user_id,
            node="categorizer",
            step_data={
                "status": "completed",
                "started_at": started_at,
                "completed_at": _utcnow_iso(),
                "model_version": deployment,
                "prompt_version": CATEGORIZER_PROMPT_VERSION,
                "input_hash": input_hash,
                "output": _serialize_categorized(categorized),
            },
        )
        # Resumen por categoría L1 para visibilidad rápida
        cat_counts: dict[str, int] = {}
        for tx in enriched_txs:
            key = tx.categoria_l1.value
            cat_counts[key] = cat_counts.get(key, 0) + 1
        log.info(
            "analysis: categorizer completed",
            node="categorizer",
            n_transactions=len(enriched_txs),
            categories=cat_counts,
            elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
        return categorized


__all__ = ["AnalysisOrchestrator", "_build_summary"]
