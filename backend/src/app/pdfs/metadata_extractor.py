"""metadata_extractor — extracción determinística de metadata BCP Visa con pypdf.

Algoritmo (D13 + D16 spec.md §3.7): anclado al patrón **único** que aparece en
la cabecera de cada página del estado de cuenta BCP Visa:

    NNNN-NNXX-XXXX-NNNN  DD/MM/YY  DD/MM/YY        ← línea ciclo
    └── card masked ──┘ └─start─┘ └─ end ─┘
    ...
    ANY_DIGITS  DD/MM/YY                            ← siguiente DD/MM/YY = payment_due
                └─ payment_due_date ─┘

Donde:
  - El número de tarjeta tiene formato fijo BCP (8 dígitos enmascarados).
  - Las dos primeras DD/MM/YY corresponden al ciclo de facturación
    ("Del ... Al (día de cierre)").
  - La SIGUIENTE DD/MM/YY en el texto remanente es la fecha límite de pago.

NO se usa fallback genérico "Del...Al" porque el PDF contiene también la
cláusula "PERIODO Del 01/10/YYYY al 30/09/YYYY" del fee de membresía anual,
que produciría falso positivo (verificado con `examples/visa/Enero2026.PDF.pdf`
en E2E real — ver plan §2.6.6 A).

Failure-safe: si pypdf falla, regex no matchea, o el PDF no es estructurado,
retorna `{}`. El feature `analisis-pdf-bcp-visa` lo intentará de nuevo con
más contexto (LLM-assisted).
"""

from __future__ import annotations

import io
import re
from datetime import date
from typing import Any, Optional

import pypdf

# D13 — patrón único anclado al número de tarjeta enmascarado BCP.
# El whitespace entre los 3 grupos puede ser espacios, tabs o no-break-space.
_BILLING_CYCLE_RE = re.compile(
    r"(?P<card>\d{4}-\d{2}[Xx*]{2}-[Xx*]{4}-(?P<last4>\d{4}))\s+"
    r"(?P<start>\d{2}/\d{2}/\d{2})\s+"
    r"(?P<end>\d{2}/\d{2}/\d{2})"
)

# D16 — siguiente fecha DD/MM/YY en el texto después del ciclo.
_NEXT_DATE_RE = re.compile(r"\b(\d{2}/\d{2}/\d{2})\b")


def _parse_date(text: str) -> Optional[date]:
    """Parsea DD/MM/YY. Asume 20XX si año es de 2 dígitos."""
    parts = text.split("/")
    if len(parts) != 3:
        return None
    try:
        day, month, year_str = parts
        year = int(year_str)
        if year < 100:
            year += 2000
        return date(year=year, month=int(month), day=int(day))
    except (ValueError, TypeError):
        return None


def try_extract_metadata(content: bytes) -> dict[str, Any]:
    """Extrae period_start, period_end, card_last4, payment_due_date del PDF BCP Visa.

    Retorna dict con keys posibles `period_start`, `period_end`, `card_last4`,
    `payment_due_date`. Failure-safe: cualquier excepción o ausencia del
    patrón base → dict vacío. `payment_due_date` puede faltar incluso si los
    otros se extrajeron (no es crítico para el funcionamiento del feature).
    """
    try:
        reader = pypdf.PdfReader(io.BytesIO(content))
        # Lee solo las primeras 2 páginas (la cabecera del ciclo de
        # facturación se repite en cada página, así que con la primera basta).
        max_pages = min(2, len(reader.pages))
        text_parts: list[str] = []
        for i in range(max_pages):
            try:
                page_text = reader.pages[i].extract_text() or ""
                text_parts.append(page_text)
            except Exception:  # noqa: BLE001
                continue
        text = "\n".join(text_parts)
    except Exception:  # noqa: BLE001
        return {}

    cycle_match = _BILLING_CYCLE_RE.search(text)
    if not cycle_match:
        return {}

    out: dict[str, Any] = {"card_last4": cycle_match.group("last4")}
    if start := _parse_date(cycle_match.group("start")):
        out["period_start"] = start
    if end := _parse_date(cycle_match.group("end")):
        out["period_end"] = end

    # D16: buscar la siguiente DD/MM/YY en el texto remanente.
    # El cycle_match captura: card NNNN-NNXX-XXXX-NNNN + start + end.
    # La siguiente fecha en el texto extraído por pypdf será payment_due_date.
    remainder = text[cycle_match.end():]
    if due_match := _NEXT_DATE_RE.search(remainder):
        if due_date := _parse_date(due_match.group(1)):
            out["payment_due_date"] = due_date

    return out
