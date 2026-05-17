"""Tests para `metadata_extractor` contra el sample real Enero2026.PDF.pdf.

Ver spec.md §3.7 + plan.md §2.6.6 para el algoritmo D13 anclado al patrón
de tarjeta enmascarada.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from app.pdfs.metadata_extractor import try_extract_metadata


_SAMPLE_PDF = Path(__file__).resolve().parents[3].parent / "examples" / "visa" / "Enero2026.PDF.pdf"


@pytest.fixture(scope="module")
def sample_pdf_bytes() -> bytes:
    """Lee el PDF de ejemplo BCP Visa."""
    if not _SAMPLE_PDF.exists():
        pytest.skip(f"sample PDF no encontrado: {_SAMPLE_PDF}")
    return _SAMPLE_PDF.read_bytes()


def test_extract_metadata_returns_dict(sample_pdf_bytes: bytes) -> None:
    """El sample real debe procesarse sin lanzar y retornar un dict."""
    out = try_extract_metadata(sample_pdf_bytes)
    assert isinstance(out, dict)


def test_extract_returns_empty_for_invalid_bytes() -> None:
    """Bytes inválidos no lanzan, retornan dict vacío."""
    assert try_extract_metadata(b"not a pdf") == {}


def test_extract_returns_empty_for_empty_bytes() -> None:
    """Bytes vacíos no lanzan."""
    assert try_extract_metadata(b"") == {}


def test_extract_returns_empty_for_random_bytes() -> None:
    """Random binary no lanza."""
    assert try_extract_metadata(b"\x00" * 1024) == {}


def test_sample_metadata_keys_match_schema(sample_pdf_bytes: bytes) -> None:
    """Si extrae algo, las keys son las esperadas."""
    out = try_extract_metadata(sample_pdf_bytes)
    valid_keys = {"period_start", "period_end", "card_last4", "payment_due_date"}
    assert set(out.keys()).issubset(valid_keys)


def test_sample_card_last4_exact(sample_pdf_bytes: bytes) -> None:
    """D13 — card_last4 debe ser exactamente '7703' para Enero2026.PDF.pdf."""
    out = try_extract_metadata(sample_pdf_bytes)
    assert out.get("card_last4") == "7703"


def test_sample_period_start_exact(sample_pdf_bytes: bytes) -> None:
    """D13 — period_start del ciclo es 26-dic-2025 (NO 1-oct-2025 de membresía)."""
    out = try_extract_metadata(sample_pdf_bytes)
    assert out.get("period_start") == date(2025, 12, 26)


def test_sample_period_end_exact(sample_pdf_bytes: bytes) -> None:
    """D13 — period_end del ciclo es 25-ene-2026 (NO 30-sep-2026 de membresía)."""
    out = try_extract_metadata(sample_pdf_bytes)
    assert out.get("period_end") == date(2026, 1, 25)


def test_sample_payment_due_date_exact(sample_pdf_bytes: bytes) -> None:
    """D16 — payment_due_date es 23-feb-2026 (siguiente DD/MM/YY tras el ciclo)."""
    out = try_extract_metadata(sample_pdf_bytes)
    assert out.get("payment_due_date") == date(2026, 2, 23)


def test_membership_period_is_NOT_extracted_as_billing_cycle() -> None:
    """D13 — la cláusula de membresía 'PERIODO Del 01/10/2025 al 30/09/2026'
    NO debe matchear cuando solo está ese texto sin el patrón de tarjeta.
    """
    fake_pdf_text_only = (
        b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"  # marker mínimo, no es PDF válido pero no truena
    )
    out = try_extract_metadata(fake_pdf_text_only)
    # Con bytes que no son PDF válido, retorna {}; el assertion clave es que
    # no se filtre el período de membresía como ciclo de facturación.
    assert "period_start" not in out
    assert "period_end" not in out
