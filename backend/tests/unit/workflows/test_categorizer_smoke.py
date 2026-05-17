"""Smoke test del Categorizer contra Foundry real — Capa 2 (spec §D4).

**Marker**: `foundry_real` — opt-in. Valida que `DefaultAzureCredential` +
deployment configurado funcionan end-to-end con una llamada mínima.

NO valida calidad de categorización (eso es Capa 3 `eval_llm`).

Cómo correr:
    az login
    pytest tests/unit/workflows/test_categorizer_smoke.py -m foundry_real -v
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from workflows.monthly_analysis.categorizer import categorize_transactions
from workflows.monthly_analysis.models import CategoriaL1, RawTransaction


@pytest.mark.foundry_real
async def test_smoke_single_transaction_round_trip():
    """Una transacción → respuesta parseable, sin crash de credentials/deployment."""
    try:
        from azure.identity.aio import DefaultAzureCredential
        from agent_framework.foundry import FoundryChatClient
    except ImportError as exc:
        pytest.skip(f"deps no disponibles: {exc}")

    from framework.config import get_settings

    settings = get_settings()
    if not settings.foundry.project_endpoint:
        pytest.skip("foundry.project_endpoint no configurado en local.toml")

    raw = [
        RawTransaction(
            fecha_proceso=date(2026, 1, 5),
            fecha_consumo=date(2026, 1, 3),
            descripcion="EBN*NETFLIX LIMA PE",
            tipo_operacion="CONSUMO",
            monto=Decimal("52.90"),
            currency="PEN",
        )
    ]

    async with DefaultAzureCredential() as credential:
        client = FoundryChatClient(
            project_endpoint=settings.foundry.project_endpoint,
            model=settings.foundry.deployment_mini,
            credential=credential,
        )
        enriched, meta = await categorize_transactions(
            client, raw, model_deployment=settings.foundry.deployment_mini
        )

    assert len(enriched) == 1
    tx = enriched[0]
    assert tx.merchant_normalized
    assert isinstance(tx.categoria_l1, CategoriaL1)
    assert meta["model_version"] == settings.foundry.deployment_mini
