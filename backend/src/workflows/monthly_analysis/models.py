"""Pydantic models del feature analisis-pdf-bcp-visa@v0.1.0.

Estructura de tipos para los 2 nodos del workflow vertical slim:
- Extractor (determinístico, sin LLM) → `ExtractedStatement`
- Categorizer (gpt-5.4-mini) → `CategorizedTransactions`

El orquestador combina ambos en `MonthlyAnalysis` con `AnalysisSummary`
calculado (totales por moneda y por categoría L1).

Ver spec §3.2-§3.5 para semántica completa.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
class StatementHeader(BaseModel):
    """Header del PDF BCP Visa — 13 campos determinísticos."""

    model_config = ConfigDict(frozen=True)

    card_last4: str = Field(min_length=4, max_length=4)
    period_start: date
    period_end: date
    payment_due_date: date

    linea_credito_soles: Decimal
    linea_utilizada_soles: Decimal
    credito_disponible_soles: Decimal

    pago_minimo_soles: Decimal
    pago_minimo_usd: Decimal
    pago_total_soles: Decimal
    pago_total_usd: Decimal

    tea_compras_soles: Decimal
    tea_compras_usd: Decimal


# ---------------------------------------------------------------------------
# Raw / Categorized transactions
# ---------------------------------------------------------------------------
TipoOperacion = Literal["CONSUMO", "PAGO"]
Currency = Literal["PEN", "USD"]


class RawTransaction(BaseModel):
    """Transacción tal cual sale del Extractor (sin LLM)."""

    model_config = ConfigDict(frozen=True)

    fecha_proceso: date
    fecha_consumo: date
    descripcion: str            # raw del PDF
    tipo_operacion: TipoOperacion
    monto: Decimal              # positivo CONSUMO, negativo PAGO
    currency: Currency


class CategoriaL1(str, Enum):
    """Enum cerrado de 13 categorías Nivel 1 (D6)."""

    ALIMENTACION = "Alimentación"
    RESTAURANTES = "Restaurantes"
    SALUD = "Salud"
    BIENESTAR = "Bienestar"
    TRANSPORTE = "Transporte"
    SUSCRIPCIONES = "Suscripciones"
    VIAJES = "Viajes"
    HOGAR_SERVICIOS = "Hogar y servicios"
    COMPRAS = "Compras"
    ENTRETENIMIENTO = "Entretenimiento"
    EDUCACION = "Educación"
    CARGOS_BANCARIOS = "Cargos bancarios"
    OTROS = "Otros"


class Transaction(RawTransaction):
    """Transacción tras pasar por el Categorizer LLM."""

    merchant_normalized: str    # "Galax Market" desde "GALAX MARKET Chorrillos PE"
    city: str | None = None
    categoria_l1: CategoriaL1
    categoria_l2: str           # libre, string corto


# ---------------------------------------------------------------------------
# Outputs de cada nodo
# ---------------------------------------------------------------------------
class ExtractedStatement(BaseModel):
    """Output del nodo Extractor."""

    model_config = ConfigDict(frozen=True)

    header: StatementHeader
    transactions: list[RawTransaction]


class CategorizedTransactions(BaseModel):
    """Output del nodo Categorizer (mismo header, transacciones enriquecidas)."""

    model_config = ConfigDict(frozen=True)

    header: StatementHeader
    transactions: list[Transaction]


# ---------------------------------------------------------------------------
# Summary calculado por el orquestador (no LLM)
# ---------------------------------------------------------------------------
class CategorySpend(BaseModel):
    """Total de gasto por categoría L1 — calculado por el orquestador."""

    model_config = ConfigDict(frozen=True)

    categoria_l1: CategoriaL1
    total_soles: Decimal
    total_usd: Decimal
    n_transactions: int
    percentage: Decimal         # del total_consumo de la moneda dominante


class AnalysisSummary(BaseModel):
    """Resumen agregado del statement — totales por categoría y moneda."""

    model_config = ConfigDict(frozen=True)

    total_transactions: int
    total_consumo_soles: Decimal
    total_consumo_usd: Decimal
    by_category_l1: list[CategorySpend]
    period_start: date
    period_end: date


class MonthlyAnalysis(BaseModel):
    """Root model del payload final persistido en `monthly_analyses.payload`."""

    model_config = ConfigDict(frozen=True)

    header: StatementHeader
    transactions: list[Transaction]
    summary: AnalysisSummary
    generated_at: datetime
    model_versions: dict[str, str]
    prompt_versions: dict[str, str]
