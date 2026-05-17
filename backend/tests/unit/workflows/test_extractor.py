"""Golden tests del Extractor — qa-e2e@v0.1.0 T1.4.

ADR-002 capa 1 (TDD-first) + spec §6.1 / D11:

Los valores exactos esperados están persistidos en
`FEATURES/analisis-pdf-bcp-visa/fixtures/extractor_golden.json`,
revisados manualmente contra el PDF fuente `examples/visa/Enero2026.PDF.pdf`.

Estos tests se escribieron ANTES del código del Extractor. La implementación
debe satisfacerlos asertivamente.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from workflows.monthly_analysis.extractor import extract
from workflows.monthly_analysis.models import (
    ExtractedStatement,
    RawTransaction,
    StatementHeader,
)


_REPO_ROOT = Path(__file__).resolve().parents[3].parent
_SAMPLE_PDF = _REPO_ROOT / "examples" / "visa" / "Enero2026.PDF.pdf"
_GOLDEN = _REPO_ROOT / "FEATURES" / "analisis-pdf-bcp-visa" / "fixtures" / "extractor_golden.json"


def _has_fixture() -> bool:
    return _SAMPLE_PDF.exists() and _GOLDEN.exists()


pytestmark = pytest.mark.skipif(
    not _has_fixture(),
    reason=f"Fixture missing: {_SAMPLE_PDF} or {_GOLDEN}",
)


@pytest.fixture(scope="module")
def pdf_bytes() -> bytes:
    return _SAMPLE_PDF.read_bytes()


@pytest.fixture(scope="module")
def golden() -> dict:
    with open(_GOLDEN, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def extracted(pdf_bytes: bytes) -> ExtractedStatement:
    """Single invocation del extractor compartida entre tests del módulo."""
    return extract(pdf_bytes)


# ---------------------------------------------------------------------------
# Header — 13 campos
# ---------------------------------------------------------------------------
def test_header_card_last4(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.card_last4 == golden["header"]["card_last4"]


def test_header_period_start(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.period_start.isoformat() == golden["header"]["period_start"]


def test_header_period_end(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.period_end.isoformat() == golden["header"]["period_end"]


def test_header_payment_due_date(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.payment_due_date.isoformat() == golden["header"]["payment_due_date"]


def test_header_linea_credito(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.linea_credito_soles == Decimal(golden["header"]["linea_credito_soles"])


def test_header_linea_utilizada(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.linea_utilizada_soles == Decimal(golden["header"]["linea_utilizada_soles"])


def test_header_credito_disponible(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.credito_disponible_soles == Decimal(golden["header"]["credito_disponible_soles"])


def test_header_pago_minimo_soles(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.pago_minimo_soles == Decimal(golden["header"]["pago_minimo_soles"])


def test_header_pago_minimo_usd(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.pago_minimo_usd == Decimal(golden["header"]["pago_minimo_usd"])


def test_header_pago_total_soles(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.pago_total_soles == Decimal(golden["header"]["pago_total_soles"])


def test_header_pago_total_usd(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.pago_total_usd == Decimal(golden["header"]["pago_total_usd"])


def test_header_tea_soles(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.tea_compras_soles == Decimal(golden["header"]["tea_compras_soles"])


def test_header_tea_usd(extracted: ExtractedStatement, golden: dict) -> None:
    assert extracted.header.tea_compras_usd == Decimal(golden["header"]["tea_compras_usd"])


# ---------------------------------------------------------------------------
# Transactions — 31 transacciones
# ---------------------------------------------------------------------------
def test_total_transactions_count(extracted: ExtractedStatement, golden: dict) -> None:
    assert len(extracted.transactions) == len(golden["transactions"])
    assert len(extracted.transactions) == 31


def test_transactions_pen_count(extracted: ExtractedStatement) -> None:
    pen = [t for t in extracted.transactions if t.currency == "PEN"]
    assert len(pen) == 27


def test_transactions_usd_count(extracted: ExtractedStatement) -> None:
    usd = [t for t in extracted.transactions if t.currency == "USD"]
    assert len(usd) == 4


def test_transactions_pago_count(extracted: ExtractedStatement) -> None:
    pagos = [t for t in extracted.transactions if t.tipo_operacion == "PAGO"]
    assert len(pagos) == 2


def test_transactions_consumo_count(extracted: ExtractedStatement) -> None:
    consumos = [t for t in extracted.transactions if t.tipo_operacion == "CONSUMO"]
    assert len(consumos) == 29


def test_transaction_first_matches_golden(extracted: ExtractedStatement, golden: dict) -> None:
    """Primer transacción: MFAE01 GUARDIA PERUANA — sirve como anchor."""
    actual = extracted.transactions[0]
    expected = golden["transactions"][0]
    assert actual.fecha_proceso == date.fromisoformat(expected["fecha_proceso"])
    assert actual.fecha_consumo == date.fromisoformat(expected["fecha_consumo"])
    assert actual.descripcion == expected["descripcion"]
    assert actual.tipo_operacion == expected["tipo_operacion"]
    assert actual.monto == Decimal(expected["monto"])
    assert actual.currency == expected["currency"]


def test_transaction_last_matches_golden(extracted: ExtractedStatement, golden: dict) -> None:
    """Última transacción: AIRBNB en USD — valida final del parsing + currency switch."""
    actual = extracted.transactions[-1]
    expected = golden["transactions"][-1]
    assert actual.fecha_proceso == date.fromisoformat(expected["fecha_proceso"])
    assert actual.fecha_consumo == date.fromisoformat(expected["fecha_consumo"])
    assert actual.descripcion == expected["descripcion"]
    assert actual.tipo_operacion == expected["tipo_operacion"]
    assert actual.monto == Decimal(expected["monto"])
    assert actual.currency == expected["currency"]


def test_pago_pen_signo_negativo(extracted: ExtractedStatement) -> None:
    """PAGOS PEN deben tener monto negativo."""
    pago_pen = next(t for t in extracted.transactions
                    if t.tipo_operacion == "PAGO" and t.currency == "PEN")
    assert pago_pen.monto == Decimal("-2012.11")


def test_pago_usd_signo_negativo(extracted: ExtractedStatement) -> None:
    """PAGOS USD deben tener monto negativo."""
    pago_usd = next(t for t in extracted.transactions
                    if t.tipo_operacion == "PAGO" and t.currency == "USD")
    assert pago_usd.monto == Decimal("-191.00")


def test_all_transactions_match_golden(extracted: ExtractedStatement, golden: dict) -> None:
    """Comparación item-by-item de las 31 transacciones contra golden."""
    assert len(extracted.transactions) == len(golden["transactions"])
    for i, (actual, expected) in enumerate(zip(extracted.transactions, golden["transactions"])):
        assert actual.fecha_proceso == date.fromisoformat(expected["fecha_proceso"]), f"tx[{i}].fecha_proceso"
        assert actual.fecha_consumo == date.fromisoformat(expected["fecha_consumo"]), f"tx[{i}].fecha_consumo"
        assert actual.descripcion == expected["descripcion"], f"tx[{i}].descripcion"
        assert actual.tipo_operacion == expected["tipo_operacion"], f"tx[{i}].tipo_operacion"
        assert actual.monto == Decimal(expected["monto"]), f"tx[{i}].monto"
        assert actual.currency == expected["currency"], f"tx[{i}].currency"


def test_consumo_pen_total_matches_pago_total_minus_intereses_seguro(
    extracted: ExtractedStatement,
) -> None:
    """Sum de CONSUMO PEN debe sumar 1983.48 (= pago_total_soles 2000.14 - intereses 11.45 - seguro 5.21)."""
    consumo_pen = sum(
        t.monto for t in extracted.transactions
        if t.tipo_operacion == "CONSUMO" and t.currency == "PEN"
    )
    assert consumo_pen == Decimal("1983.48")


def test_consumo_usd_total_matches_pago_total_usd(extracted: ExtractedStatement) -> None:
    """Sum de CONSUMO USD debe sumar exactamente pago_total_usd 99.10."""
    consumo_usd = sum(
        t.monto for t in extracted.transactions
        if t.tipo_operacion == "CONSUMO" and t.currency == "USD"
    )
    assert consumo_usd == Decimal("99.10")


# ---------------------------------------------------------------------------
# Edge cases / failure modes
# ---------------------------------------------------------------------------
def test_extract_empty_bytes_raises() -> None:
    """Bytes vacíos → raise específico, no silent pass."""
    with pytest.raises(Exception):
        extract(b"")


def test_extract_invalid_bytes_raises() -> None:
    """Bytes no-PDF → raise."""
    with pytest.raises(Exception):
        extract(b"not a pdf at all\n" * 100)
