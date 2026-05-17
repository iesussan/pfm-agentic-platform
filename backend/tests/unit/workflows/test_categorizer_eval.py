"""Eval LLM del Categorizer — Capa 3 del test strategy (spec §D4).

**Marker**: `eval_llm` — opt-in. Requiere credenciales Azure válidas (az login
o managed identity) y configuración Foundry en `local.toml`.

**Criterio**: F1 macro ≥ 0.95 sobre `categoria_l1` para las 31 transacciones
del fixture Enero 2026 (ver `extractor_golden.json` + `categorizer_ground_truth.json`).

Cómo correr:
    pytest tests/unit/workflows/test_categorizer_eval.py -m eval_llm -v
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from workflows.monthly_analysis.categorizer import categorize_transactions
from workflows.monthly_analysis.models import CategoriaL1, RawTransaction


GOLDEN_PATH = (
    Path(__file__).resolve().parents[3].parent
    / "FEATURES/analisis-pdf-bcp-visa/fixtures/extractor_golden.json"
)
GROUND_TRUTH_PATH = (
    Path(__file__).resolve().parents[3].parent
    / "FEATURES/analisis-pdf-bcp-visa/fixtures/categorizer_ground_truth.json"
)


def _load_raw_transactions() -> list[RawTransaction]:
    data = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    return [
        RawTransaction(
            fecha_proceso=date.fromisoformat(tx["fecha_proceso"]),
            fecha_consumo=date.fromisoformat(tx["fecha_consumo"]),
            descripcion=tx["descripcion"],
            tipo_operacion=tx["tipo_operacion"],
            monto=Decimal(tx["monto"]),
            currency=tx["currency"],
        )
        for tx in data["transactions"]
    ]


def _load_ground_truth() -> list[CategoriaL1]:
    data = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    return [CategoriaL1(item["categoria_l1"]) for item in data["expected"]]


def _f1_macro(y_true: list[CategoriaL1], y_pred: list[CategoriaL1]) -> float:
    """F1 macro: promedio simple de F1 por clase, sin ponderar por soporte."""
    assert len(y_true) == len(y_pred)
    classes = set(y_true) | set(y_pred)
    f1s: list[float] = []
    for cls in classes:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == cls and p == cls)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != cls and p == cls)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == cls and p != cls)
        if tp + fp == 0 or tp + fn == 0:
            precision = recall = 0.0
        else:
            precision = tp / (tp + fp)
            recall = tp / (tp + fn)
        if precision + recall == 0:
            f1 = 0.0
        else:
            f1 = 2 * precision * recall / (precision + recall)
        f1s.append(f1)
    return sum(f1s) / len(f1s) if f1s else 0.0


def _accuracy(y_true: list[CategoriaL1], y_pred: list[CategoriaL1]) -> float:
    return sum(1 for t, p in zip(y_true, y_pred) if t == p) / len(y_true)


@pytest.mark.eval_llm
async def test_categorizer_f1_meets_threshold():
    """F1 macro ≥ 0.95 sobre categoria_l1 del fixture (D4 criterio)."""
    try:
        from azure.identity.aio import DefaultAzureCredential
        from agent_framework.foundry import FoundryChatClient
    except ImportError as exc:
        pytest.skip(f"deps no disponibles: {exc}")

    from framework.config import get_settings

    settings = get_settings()
    if not settings.foundry.project_endpoint:
        pytest.skip("foundry.project_endpoint no configurado")

    raw = _load_raw_transactions()
    expected = _load_ground_truth()

    async with DefaultAzureCredential() as credential:
        client = FoundryChatClient(
            project_endpoint=settings.foundry.project_endpoint,
            model=settings.foundry.deployment_mini,
            credential=credential,
        )
        enriched, _ = await categorize_transactions(
            client, raw, model_deployment=settings.foundry.deployment_mini
        )

    predicted = [tx.categoria_l1 for tx in enriched]
    f1 = _f1_macro(expected, predicted)
    acc = _accuracy(expected, predicted)

    # Diagnóstico para CI logs
    mismatches: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for i, (e, p) in enumerate(zip(expected, predicted)):
        if e != p:
            mismatches[raw[i].descripcion].append((e.value, p.value))
    if mismatches:
        print(f"\n[eval] F1={f1:.3f} accuracy={acc:.3f} mismatches:")
        for desc, pairs in mismatches.items():
            for true_, pred_ in pairs:
                print(f"  '{desc}': expected={true_} predicted={pred_}")

    assert f1 >= 0.95, f"F1 macro={f1:.3f} debajo del threshold 0.95"
