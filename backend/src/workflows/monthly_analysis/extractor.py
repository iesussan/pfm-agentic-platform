"""Extractor BCP Visa determinístico — feature analisis-pdf-bcp-visa@v0.1.0.

Sin LLM. pdfplumber para extraer texto + tabla. Reglas determinísticas para
inferir año implícito (`Dic` → period_start.year, `Ene` → period_end.year)
y mapear columnas Soles/Dólares a `currency` + signo PAGO.

Ver spec §3.2 + D9 + D11. Golden file:
`FEATURES/analisis-pdf-bcp-visa/fixtures/extractor_golden.json`.
"""

from __future__ import annotations

import io
import re
from datetime import date
from decimal import Decimal
from typing import Literal

import pdfplumber

from workflows.monthly_analysis.models import (
    ExtractedStatement,
    RawTransaction,
    StatementHeader,
)


# ---------------------------------------------------------------------------
# Excepciones
# ---------------------------------------------------------------------------
class ExtractorError(Exception):
    """Raise cuando el PDF no es parseable como BCP Visa."""


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
# Meses abreviados castellano que aparecen en BCP. "Set" es la convención
# antigua (Septiembre); BCP usa "Set" en cabeceras pero "Sep" puede aparecer.
_MESES = {
    "Ene": 1, "Feb": 2, "Mar": 3, "Abr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Ago": 8, "Set": 9, "Sep": 9, "Oct": 10, "Nov": 11, "Dic": 12,
}

# Header regex — ancla al patrón estándar `NNNN-NNXX-XXXX-NNNN DD/MM/YY DD/MM/YY`
_HEADER_BILLING_CYCLE_RE = re.compile(
    r"(?P<card>\d{4}-\d{2}[Xx*]{2}-[Xx*]{4}-(?P<last4>\d{4}))\s+"
    r"(?P<start>\d{2}/\d{2}/\d{2})\s+"
    r"(?P<end>\d{2}/\d{2}/\d{2})"
)

_HEADER_PAYMENT_DUE_RE = re.compile(
    r"Fecha l[íi]mite de pago\s*\n\s*(\d{2}/\d{2}/\d{2})"
)

_HEADER_LINEAS_RE = re.compile(
    r"En soles\s+\S+\s+"
    r"(?P<linea>[\d,]+\.\d{2}|\d{1,3}(?:,\d{3})*)\s+"
    r"(?P<utilizada>[\d,]+\.\d{2})\s+"
    r"(?P<disponible>[\d,]+\.\d{2})"
)

_HEADER_PAGOS_SOLES_RE = re.compile(
    r"Pago m[ií]nimo S/\s+Pago total S/[^\n]*\n([\d,]+\.\d{2})\s+([\d,]+\.\d{2})"
)
_HEADER_PAGOS_USD_RE = re.compile(
    r"Pago m[ií]nimo US\$\s+Pago total US\$\s*\n([\d,]+\.\d{2})\s+([\d,]+\.\d{2})"
)

# Líneas crédito: aparecen en una línea sola tras la cabecera `Línea de crédito S/...`
# Formato: "20,700 2,339.35 18,360.65 En dólares 194-..."
_HEADER_LINEAS_CRED_RE = re.compile(
    r"\n(\d{1,3}(?:,\d{3})*)\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+En d[óo]lares"
)

# TEA regex — aparece en pag 2 ¿cómo está compuesta tu deuda?
_HEADER_TEA_RE = re.compile(
    r"Compras\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s*%\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s*%"
)

# Transaction date pattern (e.g. "29Dic", "02Ene")
_DATE_TX_RE = re.compile(r"^(\d{1,2})(Ene|Feb|Mar|Abr|May|Jun|Jul|Ago|Set|Sep|Oct|Nov|Dic)$")

# Línea completa de transacción en el texto plano de page 1:
#   "29Dic 26Dic MFAE01 GUARDIA PERUANA LIMA PE CONSUMO 38.60"
#   "05Ene 05Ene PAGO BANCA MOVIL PAGO 2,012.11-"
_TX_LINE_RE = re.compile(
    r"^"
    r"(?P<fp>\d{1,2}(?:Ene|Feb|Mar|Abr|May|Jun|Jul|Ago|Set|Sep|Oct|Nov|Dic))\s+"
    r"(?P<fc>\d{1,2}(?:Ene|Feb|Mar|Abr|May|Jun|Jul|Ago|Set|Sep|Oct|Nov|Dic))\s+"
    r"(?P<desc>.+?)\s+"
    r"(?P<tipo>CONSUMO|PAGO)\s+"
    r"(?P<monto>[\d,]+\.\d{2}-?)"
    r"\s*$"
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _to_decimal(text: str) -> Decimal:
    """'2,012.11' → Decimal('2012.11'). Acepta también '2,012.11-' (signo trailing)."""
    cleaned = text.strip().replace(",", "")
    is_negative = cleaned.endswith("-")
    if is_negative:
        cleaned = cleaned[:-1]
    value = Decimal(cleaned)
    return -value if is_negative else value


def _parse_dd_mm_yy(text: str) -> date:
    """'26/12/25' → date(2025, 12, 26). Año 2-dig asume 20YY."""
    parts = text.split("/")
    if len(parts) != 3:
        raise ExtractorError(f"invalid date format: {text!r}")
    d, m, y = int(parts[0]), int(parts[1]), int(parts[2])
    if y < 100:
        y += 2000
    return date(year=y, month=m, day=d)


def _parse_tx_date(token: str, period_start: date, period_end: date) -> date:
    """'29Dic' + (period_start=2025-12-26, period_end=2026-01-25) → date(2025, 12, 29).

    Año implícito: si mes >= period_start.month → period_start.year;
    si mes < period_start.month → period_end.year.
    """
    m = _DATE_TX_RE.match(token.strip())
    if not m:
        raise ExtractorError(f"invalid tx date: {token!r}")
    day = int(m.group(1))
    month = _MESES[m.group(2)]
    if month >= period_start.month:
        year = period_start.year
    else:
        year = period_end.year
    return date(year=year, month=month, day=day)


def _split_table_cell(cell: str) -> list[str]:
    """Cada celda de pdfplumber viene multi-line. Split por '\\n' + strip."""
    return [line.strip() for line in (cell or "").split("\n") if line.strip()]


# ---------------------------------------------------------------------------
# Header extraction
# ---------------------------------------------------------------------------
def _extract_header(page1_text: str, page2_text: str) -> StatementHeader:
    """Parsea los 13 campos del header desde el texto extraído de page 1+2."""

    # 1. Card + ciclo (page 1)
    cycle = _HEADER_BILLING_CYCLE_RE.search(page1_text)
    if not cycle:
        raise ExtractorError(
            "header: no se encontró patrón NNNN-NNXX-XXXX-NNNN DD/MM/YY DD/MM/YY"
        )
    card_last4 = cycle.group("last4")
    period_start = _parse_dd_mm_yy(cycle.group("start"))
    period_end = _parse_dd_mm_yy(cycle.group("end"))

    # 2. Payment due date — aparece tras "Fecha límite de pago\n"
    pdue = _HEADER_PAYMENT_DUE_RE.search(page1_text)
    if not pdue:
        raise ExtractorError("header: payment_due_date no encontrado")
    payment_due_date = _parse_dd_mm_yy(pdue.group(1))

    # 3. Líneas crédito (línea: "20,700 2,339.35 18,360.65 En dólares ...")
    lc_match = _HEADER_LINEAS_CRED_RE.search(page1_text)
    if not lc_match:
        raise ExtractorError("header: líneas crédito no encontradas")
    linea_credito = _to_decimal(lc_match.group(1))
    linea_utilizada = _to_decimal(lc_match.group(2))
    credito_disponible = _to_decimal(lc_match.group(3))

    # 4. Pagos S/
    pagos_soles = _HEADER_PAGOS_SOLES_RE.search(page1_text)
    if not pagos_soles:
        raise ExtractorError("header: pago_minimo/total S/ no encontrado")
    pago_minimo_soles = _to_decimal(pagos_soles.group(1))
    pago_total_soles = _to_decimal(pagos_soles.group(2))

    # 5. Pagos US$
    pagos_usd = _HEADER_PAGOS_USD_RE.search(page1_text)
    if not pagos_usd:
        raise ExtractorError("header: pago_minimo/total US$ no encontrado")
    pago_minimo_usd = _to_decimal(pagos_usd.group(1))
    pago_total_usd = _to_decimal(pagos_usd.group(2))

    # 6. TEA (page 2)
    tea = _HEADER_TEA_RE.search(page2_text)
    if not tea:
        raise ExtractorError("header: TEA no encontrada en page 2")
    tea_compras_soles = _to_decimal(tea.group(2))
    tea_compras_usd = _to_decimal(tea.group(4))

    return StatementHeader(
        card_last4=card_last4,
        period_start=period_start,
        period_end=period_end,
        payment_due_date=payment_due_date,
        linea_credito_soles=linea_credito,
        linea_utilizada_soles=linea_utilizada,
        credito_disponible_soles=credito_disponible,
        pago_minimo_soles=pago_minimo_soles,
        pago_minimo_usd=pago_minimo_usd,
        pago_total_soles=pago_total_soles,
        pago_total_usd=pago_total_usd,
        tea_compras_soles=tea_compras_soles,
        tea_compras_usd=tea_compras_usd,
    )


# ---------------------------------------------------------------------------
# Transactions extraction
# ---------------------------------------------------------------------------
def _count_currencies_from_table(table: list[list[str | None]]) -> tuple[int, int]:
    """Cuenta cuántas transacciones son PEN y cuántas USD usando la tabla raw.

    La tabla pdfplumber tiene una celda "montos PEN" y otra "montos USD",
    cada una con N+1 lineas (1 saldo anterior + N transacciones).
    """
    if len(table) < 2 or len(table[1]) < 5:
        raise ExtractorError("transactions table: insufficient structure")
    montos_pen = _split_table_cell(table[1][3] or "")
    montos_usd = _split_table_cell(table[1][4] or "")
    # Detectar saldo anterior: si el split de la descripción tiene "SALDO ANTERIOR"
    # entonces la primer entrada de cada columna numérica es el saldo.
    descs = _split_table_cell(table[1][2] or "")
    has_saldo = any(d.startswith("SALDO ANTERIOR") for d in descs)
    n_pen = max(0, len(montos_pen) - (1 if has_saldo else 0))
    n_usd = max(0, len(montos_usd) - (1 if has_saldo else 0))
    return n_pen, n_usd


def _extract_transactions(
    page1_text: str,
    table: list[list[str | None]],
    period_start: date,
    period_end: date,
) -> list[RawTransaction]:
    """Parsea transacciones desde el texto plano de page 1 (más limpio que la tabla).

    pdfplumber a veces parte números grandes con coma entre celdas (ej:
    "2,012.11" → desc col contiene "...PAGO 2" y soles col contiene ",012.11-").
    El texto plano preserva cada línea de transacción intacta:

        29Dic 26Dic MFAE01 GUARDIA PERUANA LIMA PE CONSUMO 38.60
        05Ene 05Ene PAGO BANCA MOVIL PAGO 2,012.11-

    Currency PEN vs USD se determina por agrupación en el PDF (primeras N son
    PEN, las últimas M son USD). Los counts vienen de la tabla raw que sí
    distingue columnas Soles/Dólares.
    """
    n_pen, n_usd = _count_currencies_from_table(table)

    transactions: list[RawTransaction] = []
    for line in page1_text.splitlines():
        line = line.strip()
        m = _TX_LINE_RE.match(line)
        if not m:
            continue

        fp = _parse_tx_date(m.group("fp"), period_start, period_end)
        fc = _parse_tx_date(m.group("fc"), period_start, period_end)
        descripcion = m.group("desc").strip()
        tipo: Literal["CONSUMO", "PAGO"] = m.group("tipo")  # type: ignore[assignment]
        monto = _to_decimal(m.group("monto"))

        # Asignar currency por orden: primeras n_pen → PEN, resto USD
        idx = len(transactions)
        if idx < n_pen:
            currency: Literal["PEN", "USD"] = "PEN"
        else:
            currency = "USD"

        # PAGO debe tener signo negativo
        if tipo == "PAGO" and monto > 0:
            monto = -monto

        transactions.append(
            RawTransaction(
                fecha_proceso=fp,
                fecha_consumo=fc,
                descripcion=descripcion,
                tipo_operacion=tipo,
                monto=monto,
                currency=currency,
            )
        )

    if len(transactions) != n_pen + n_usd:
        raise ExtractorError(
            f"text-plain parsing extrajo {len(transactions)} transacciones, "
            f"pero la tabla indica {n_pen} PEN + {n_usd} USD = {n_pen + n_usd}"
        )

    return transactions


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def extract(pdf_bytes: bytes) -> ExtractedStatement:
    """Extrae header + transacciones del PDF BCP Visa.

    Raises:
        ExtractorError: si el PDF no es parseable como BCP Visa (estructura
            esperada no encontrada).
    """
    if not pdf_bytes:
        raise ExtractorError("empty pdf bytes")

    try:
        pdf = pdfplumber.open(io.BytesIO(pdf_bytes))
    except Exception as exc:  # noqa: BLE001
        raise ExtractorError(f"pdfplumber failed to open: {exc}") from exc

    with pdf:
        if len(pdf.pages) < 1:
            raise ExtractorError("pdf has no pages")

        page1 = pdf.pages[0]
        page1_text = page1.extract_text() or ""
        page1_tables = page1.extract_tables()

        if not page1_tables:
            raise ExtractorError("page 1 has no tables")

        # Page 2 puede tener TEA. Si solo hay 1 página, raise.
        if len(pdf.pages) >= 2:
            page2_text = pdf.pages[1].extract_text() or ""
        else:
            raise ExtractorError("pdf missing page 2 (TEA expected)")

    header = _extract_header(page1_text, page2_text)
    transactions = _extract_transactions(
        page1_text,
        page1_tables[0],
        header.period_start,
        header.period_end,
    )

    return ExtractedStatement(header=header, transactions=transactions)
