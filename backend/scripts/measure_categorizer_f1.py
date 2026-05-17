"""Mide F1 macro + accuracy + per-class del Categorizer contra ground truth.

Uso:
    cd backend
    MILUCA_CONFIG_PATH=../config/local.toml uv run python scripts/measure_categorizer_f1.py

Sale a stdout. Diseñado para ser invocado dos veces (v1 baseline, v2 candidate)
y comparar manualmente en evidencias/0.1.4/.

NO modifica producción. Reusa categorize_transactions tal cual está activado en
el módulo (lee PROMPT_VERSION + PROMPT_PATH).
"""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from agent_framework.foundry import FoundryChatClient
from azure.identity.aio import DefaultAzureCredential

from framework.config import get_settings
from workflows.monthly_analysis.categorizer import (
    PROMPT_PATH,
    PROMPT_VERSION,
    categorize_transactions,
)
from workflows.monthly_analysis.models import CategoriaL1, RawTransaction

REPO_ROOT = Path(__file__).resolve().parents[2]
GOLDEN = REPO_ROOT / "FEATURES/analisis-pdf-bcp-visa/fixtures/extractor_golden.json"
GROUND_TRUTH = (
    REPO_ROOT / "FEATURES/analisis-pdf-bcp-visa/fixtures/categorizer_ground_truth.json"
)


def load_raw() -> list[RawTransaction]:
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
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


def load_ground_truth() -> list[dict]:
    data = json.loads(GROUND_TRUTH.read_text(encoding="utf-8"))
    return data["expected"]


def f1_per_class(
    y_true: list[CategoriaL1], y_pred: list[CategoriaL1]
) -> dict[str, dict[str, float]]:
    classes = sorted({*y_true, *y_pred}, key=lambda c: c.value)
    result: dict[str, dict[str, float]] = {}
    for cls in classes:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == cls and p == cls)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != cls and p == cls)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == cls and p != cls)
        support = sum(1 for t in y_true if t == cls)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if (precision + recall)
            else 0.0
        )
        result[cls.value] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": support,
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }
    return result


async def main() -> None:
    settings = get_settings()
    if not settings.foundry.project_endpoint:
        raise SystemExit("foundry.project_endpoint vacío en config")

    raw = load_raw()
    truth_items = load_ground_truth()
    expected_l1 = [CategoriaL1(item["categoria_l1"]) for item in truth_items]
    expected_l2 = [item.get("categoria_l2", "") for item in truth_items]

    print(f"[meta] PROMPT_VERSION    = {PROMPT_VERSION}")
    print(f"[meta] PROMPT_PATH       = {PROMPT_PATH.name}")
    print(f"[meta] deployment_mini   = {settings.foundry.deployment_mini}")
    print(f"[meta] N transactions    = {len(raw)}")

    async with DefaultAzureCredential() as credential:
        client = FoundryChatClient(
            project_endpoint=settings.foundry.project_endpoint,
            model=settings.foundry.deployment_mini,
            credential=credential,
        )
        enriched, metadata = await categorize_transactions(
            client, raw, model_deployment=settings.foundry.deployment_mini
        )

    print(f"[meta] metadata          = {metadata}")
    print()

    predicted_l1 = [tx.categoria_l1 for tx in enriched]
    predicted_l2 = [tx.categoria_l2 for tx in enriched]

    per_class = f1_per_class(expected_l1, predicted_l1)
    macro_f1 = sum(c["f1"] for c in per_class.values()) / len(per_class)
    accuracy_l1 = sum(1 for e, p in zip(expected_l1, predicted_l1) if e == p) / len(raw)
    l2_exact = sum(
        1 for e, p in zip(expected_l2, predicted_l2) if e and p and e.lower() == p.lower()
    ) / len(raw)

    print(f"[overall] F1 macro L1    = {macro_f1:.4f}")
    print(f"[overall] Accuracy L1    = {accuracy_l1:.4f}")
    print(f"[overall] L2 exact match = {l2_exact:.4f}  (case-insensitive)")
    print()
    print("[per-class L1]")
    print(
        f"  {'class':<35} {'support':>7} {'tp':>4} {'fp':>4} {'fn':>4} "
        f"{'prec':>6} {'rec':>6} {'f1':>6}"
    )
    for name, stats in per_class.items():
        print(
            f"  {name:<35} {stats['support']:>7d} {stats['tp']:>4d} "
            f"{stats['fp']:>4d} {stats['fn']:>4d} "
            f"{stats['precision']:>6.3f} {stats['recall']:>6.3f} {stats['f1']:>6.3f}"
        )
    print()

    mismatches: list[tuple[str, str, str, str, str]] = []
    for i, tx in enumerate(enriched):
        if expected_l1[i] != predicted_l1[i] or (
            expected_l2[i] and predicted_l2[i] and expected_l2[i].lower() != predicted_l2[i].lower()
        ):
            mismatches.append(
                (
                    raw[i].descripcion[:50],
                    expected_l1[i].value,
                    predicted_l1[i].value,
                    expected_l2[i],
                    predicted_l2[i],
                )
            )

    if mismatches:
        print(f"[mismatches] {len(mismatches)} divergencias:")
        for desc, eL1, pL1, eL2, pL2 in mismatches:
            l1_mark = "✓" if eL1 == pL1 else "✗"
            l2_mark = "✓" if eL2.lower() == pL2.lower() else "✗"
            print(f"  '{desc}'")
            print(f"    L1 {l1_mark}: expected={eL1!r:30} predicted={pL1!r}")
            print(f"    L2 {l2_mark}: expected={eL2!r:30} predicted={pL2!r}")
    else:
        print("[mismatches] none — predictions match ground truth exactly")

    print()
    merchants_by_count: dict[str, int] = defaultdict(int)
    for tx in enriched:
        merchants_by_count[tx.merchant_normalized] += 1
    print(
        f"[merchants] distinct normalized = {len(merchants_by_count)}, "
        f"top 5: {sorted(merchants_by_count.items(), key=lambda x: -x[1])[:5]}"
    )


if __name__ == "__main__":
    asyncio.run(main())
