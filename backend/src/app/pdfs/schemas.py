"""Pydantic schemas para endpoints de gestion-pdfs."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


PdfStatus = Literal["uploaded", "analyzing", "analyzed", "failed", "deleted"]


class PdfSummary(BaseModel):
    """Información reducida de un PDF para listados."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    bank: str
    card_type: str
    card_last4: Optional[str]
    period_start: Optional[date]
    period_end: Optional[date]
    payment_due_date: Optional[date]
    status: PdfStatus
    uploaded_at: datetime
    original_name: str


class PdfDetail(PdfSummary):
    """Información completa de un PDF (incluye campos técnicos)."""

    sha256: str
    size_bytes: int
    blob_path: str
    analyzed_at: Optional[datetime]
    deleted_at: Optional[datetime]


class PdfList(BaseModel):
    """Respuesta paginada de listado de PDFs."""

    items: list[PdfSummary]
    total: int
    limit: int
    offset: int


class PdfDownloadUrl(BaseModel):
    """URL SAS pre-firmada para descarga directa al cliente."""

    url: str
    expires_at: datetime
    ttl_seconds: int = Field(default=300, description="Tiempo de vida del SAS en segundos")
