"""Schemas API del feature analisis-pdf-bcp-visa@v0.1.0.

Pydantic models para serialización HTTP. Reusa los modelos canónicos de
`workflows.monthly_analysis.models` pero los envuelve en respuestas con
metadata de status del workflow (status, started_at, completed_at, error).
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

from workflows.monthly_analysis.models import MonthlyAnalysis


class AnalysisRunResponse(BaseModel):
    """Respuesta de `POST /analysis/{pdf_id}/run` cuando el workflow se lanza
    (o el estado actual cuando ya estaba corriendo / cacheado)."""

    model_config = ConfigDict(frozen=True)

    analysis_id: str
    pdf_id: str
    workflow_run_id: str
    status: str  # pending | running | completed | failed
    started_at: datetime
    cached: bool = False  # True si la respuesta viene de completado previo
    payload: Optional[MonthlyAnalysis] = None  # solo si cached y completed


class AnalysisDetail(BaseModel):
    """Respuesta de `GET /analysis/{pdf_id}` para polling del frontend."""

    model_config = ConfigDict(frozen=True)

    analysis_id: str
    pdf_id: str
    workflow_run_id: str
    status: str
    started_at: datetime
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    payload: Optional[MonthlyAnalysis] = None
    steps: dict = {}
