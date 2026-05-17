"""Evaluador extendido de calidad del Categorizer LLM (TBH.14).

Mide la calidad de un prompt del Categorizer LLM contra fixtures curados
(`categorizer_ground_truth_enero_extended.json` y
`categorizer_benchmark_febrero.json`) reportando el gate extendido
definido en `spec@0.1.1 AC-18` y `plan@0.1.5 §7.11`:

  - L1 accuracy (case-sensitive enum equality)
  - L1 macro F1 + per-class precision/recall/f1/support
  - L2 exact match (case-sensitive)
  - merchant_normalized exact accuracy (case-sensitive)
  - city exact match (None == None cuenta como match)
  - critical merchant regressions count (drift en merchants flaggeados
    `critical_merchant: true`)
  - drift_type per tx (none | merchant_normalization | category_regression |
    l2_regression | city_regression | mixed)
  - stability across runs (cuando --runs >= 2)

Uso:

    cd backend
    MILUCA_CONFIG_PATH=../config/local.toml uv run python scripts/evaluate_categorizer_prompt_quality.py \\
        --prompt-version v2 --fixture enero --runs 1 \\
        --output ../FEATURES/analisis-pdf-bcp-visa/evidencias/0.1.4/eval_enero_v2.json

    --prompt-version v1|v2          (default: el activo en categorizer.py)
    --prompt-path RUTA.md           (default: prompts/categorizer_{version}.md)
    --fixture enero|febrero         (default: enero)
    --runs N                        (default: 1; N>=2 activa stability metrics)
    --output FILE.json              (opcional; dump completo del resultado)

NO modifica producción. Hace monkey-patch transitorio de
`categorizer.PROMPT_VERSION` y `categorizer.PROMPT_PATH` solo durante la
ejecución, y los restaura al salir (incluso en caso de excepción).

Diseñado para reuso en:
  - TBH.15 Enero v1 baseline extendido
  - TBH.16 Enero v2 con métricas extendidas
  - TBH.17 stability Enero v2 3-run (--runs 3)
  - TBH.18 Febrero v2 1-run
  - TBH.19 diff v1/v2 (vía dos ejecuciones + script downstream)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from agent_framework.foundry import FoundryChatClient
from azure.identity.aio import DefaultAzureCredential

from framework.config import get_settings
from workflows.monthly_analysis import categorizer as cat_module
from workflows.monthly_analysis.categorizer import categorize_transactions
from workflows.monthly_analysis.models import CategoriaL1, RawTransaction

REPO_ROOT = Path(__file__).resolve().parents[2]
FEATURE_ROOT = REPO_ROOT / "FEATURES/analisis-pdf-bcp-visa"
PROMPTS_DIR = (
    Path(__file__).resolve().parents[1]
    / "src/workflows/monthly_analysis/prompts"
)

FIXTURES = {
    "enero": (
        FEATURE_ROOT / "fixtures/extractor_golden.json",
        FEATURE_ROOT / "fixtures/categorizer_ground_truth_enero_extended.json",
    ),
    "febrero": (
        FEATURE_ROOT / "fixtures/extractor_febrero_golden.json",
        FEATURE_ROOT / "fixtures/categorizer_benchmark_febrero.json",
    ),
}


def load_raw(extractor_path: Path) -> list[RawTransaction]:
    data = json.loads(extractor_path.read_text(encoding="utf-8"))
    return [
        RawTransaction(
            fecha_proceso=date.fromisoformat(tx["fecha_proceso"]),
            fecha_consumo=date.fromisoformat(tx["fecha_consumo"]),
            descripcion=tx["descripcion"],
            tipo_operacion=tx["tipo_operacion"],
            monto=Decimal(str(tx["monto"])),
            currency=tx["currency"],
        )
        for tx in data["transactions"]
    ]


def load_ground_truth(gt_path: Path) -> list[dict]:
    data = json.loads(gt_path.read_text(encoding="utf-8"))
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
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }
    return result


def classify_drift(
    expected: dict, predicted_l1: CategoriaL1, predicted_l2: str,
    predicted_merchant: str, predicted_city: str | None,
) -> str:
    """Clasifica el tipo de drift entre expected y predicted."""
    exp_l1 = expected.get("categoria_l1")
    exp_l2 = expected.get("categoria_l2")
    exp_merchant = expected.get("merchant_normalized")
    exp_city = expected.get("city")

    drifts = []
    if exp_l1 and predicted_l1.value != exp_l1:
        drifts.append("category_regression")
    if exp_l2 and exp_l2.lower() != (predicted_l2 or "").lower():
        drifts.append("l2_regression")
    if exp_merchant and exp_merchant != predicted_merchant:
        drifts.append("merchant_normalization")
    if exp_city != predicted_city:
        drifts.append("city_regression")

    if not drifts:
        return "none"
    if len(drifts) == 1:
        return drifts[0]
    return "mixed:" + "+".join(drifts)


def compute_metrics(
    truth_items: list[dict],
    run_result: list[dict],  # [{l1, l2, merchant, city}]
) -> dict[str, Any]:
    """Compute todas las métricas extendidas para un run."""
    n = len(truth_items)
    expected_l1 = [CategoriaL1(item["expected"]["categoria_l1"]) for item in truth_items]
    expected_l2 = [item["expected"].get("categoria_l2", "") for item in truth_items]
    expected_merchant = [item["expected"].get("merchant_normalized", "") for item in truth_items]
    expected_city = [item["expected"].get("city") for item in truth_items]
    critical_flags = [
        bool(item["expected"].get("critical_merchant", False)) for item in truth_items
    ]

    predicted_l1 = [r["l1"] for r in run_result]
    predicted_l2 = [r["l2"] for r in run_result]
    predicted_merchant = [r["merchant"] for r in run_result]
    predicted_city = [r["city"] for r in run_result]

    per_class = f1_per_class(expected_l1, predicted_l1)
    macro_f1 = round(sum(c["f1"] for c in per_class.values()) / len(per_class), 4)
    accuracy_l1 = round(
        sum(1 for e, p in zip(expected_l1, predicted_l1) if e == p) / n, 4
    )
    l2_exact = round(
        sum(
            1 for e, p in zip(expected_l2, predicted_l2)
            if e and p and e.lower() == p.lower()
        ) / n, 4
    )
    merchant_exact = round(
        sum(
            1 for e, p in zip(expected_merchant, predicted_merchant)
            if e and p and e == p  # case-sensitive
        ) / n, 4
    )
    city_match = round(
        sum(1 for e, p in zip(expected_city, predicted_city) if e == p) / n, 4
    )

    critical_regressions = 0
    critical_regression_details: list[dict] = []
    for i, is_critical in enumerate(critical_flags):
        if not is_critical:
            continue
        exp_m = expected_merchant[i]
        pred_m = predicted_merchant[i]
        if exp_m and exp_m != pred_m:
            critical_regressions += 1
            critical_regression_details.append({
                "index": truth_items[i]["index"],
                "descripcion": truth_items[i]["descripcion"][:60],
                "expected_merchant": exp_m,
                "predicted_merchant": pred_m,
            })

    drift_counts: Counter[str] = Counter()
    per_tx: list[dict] = []
    for i, item in enumerate(truth_items):
        drift = classify_drift(
            item["expected"],
            predicted_l1[i],
            predicted_l2[i],
            predicted_merchant[i],
            predicted_city[i],
        )
        drift_counts[drift] += 1
        per_tx.append({
            "index": item["index"],
            "descripcion": item["descripcion"],
            "expected": item["expected"],
            "predicted": {
                "categoria_l1": predicted_l1[i].value,
                "categoria_l2": predicted_l2[i],
                "merchant_normalized": predicted_merchant[i],
                "city": predicted_city[i],
            },
            "drift_type": drift,
            "critical_merchant": critical_flags[i],
        })

    return {
        "n": n,
        "l1_accuracy": accuracy_l1,
        "l1_macro_f1": macro_f1,
        "l2_exact_match": l2_exact,
        "merchant_normalized_exact_accuracy": merchant_exact,
        "city_exact_match": city_match,
        "critical_merchant_count": sum(critical_flags),
        "critical_merchant_regressions": critical_regressions,
        "critical_merchant_regression_details": critical_regression_details,
        "drift_distribution": dict(drift_counts),
        "per_class_l1": per_class,
        "per_tx": per_tx,
    }


def compute_stability(runs: list[list[dict]]) -> dict[str, Any]:
    """Compute stability metrics across multiple runs.

    Para cada tx, cuenta cuántos valores únicos hay en cada campo
    (l1, l2, merchant, city) a lo largo de los runs. Si el campo varía
    en cualquier run, ese tx tiene inestabilidad en ese campo.
    """
    if len(runs) < 2:
        return {"applicable": False, "n_runs": len(runs)}

    n_tx = len(runs[0])
    unstable_l1 = unstable_l2 = unstable_merchant = unstable_city = 0
    per_tx_instability: list[dict] = []

    for i in range(n_tx):
        l1_vals = {r[i]["l1"].value for r in runs}
        l2_vals = {r[i]["l2"] for r in runs}
        merchant_vals = {r[i]["merchant"] for r in runs}
        city_vals = {r[i]["city"] for r in runs}

        has_instability = (
            len(l1_vals) > 1 or len(l2_vals) > 1
            or len(merchant_vals) > 1 or len(city_vals) > 1
        )
        if len(l1_vals) > 1:
            unstable_l1 += 1
        if len(l2_vals) > 1:
            unstable_l2 += 1
        if len(merchant_vals) > 1:
            unstable_merchant += 1
        if len(city_vals) > 1:
            unstable_city += 1

        if has_instability:
            per_tx_instability.append({
                "index": i,
                "l1_unique": sorted(l1_vals),
                "l2_unique": sorted(l2_vals),
                "merchant_unique": sorted(merchant_vals),
                "city_unique": sorted(str(c) for c in city_vals),
            })

    return {
        "applicable": True,
        "n_runs": len(runs),
        "n_tx": n_tx,
        "unstable_l1_count": unstable_l1,
        "unstable_l2_count": unstable_l2,
        "unstable_merchant_count": unstable_merchant,
        "unstable_city_count": unstable_city,
        "fully_stable_count": n_tx - len(per_tx_instability),
        "per_tx_instability": per_tx_instability,
    }


async def run_categorizer_once(
    raw: list[RawTransaction], deployment: str, endpoint: str,
) -> list[dict]:
    """Ejecuta el categorizer una vez y devuelve list[{l1, l2, merchant, city}]."""
    async with DefaultAzureCredential() as credential:
        client = FoundryChatClient(
            project_endpoint=endpoint,
            model=deployment,
            credential=credential,
        )
        enriched, _ = await categorize_transactions(
            client, raw, model_deployment=deployment
        )
    return [
        {
            "l1": tx.categoria_l1,
            "l2": tx.categoria_l2,
            "merchant": tx.merchant_normalized,
            "city": tx.city,
        }
        for tx in enriched
    ]


def patch_prompt(version: str, path: Path) -> tuple[str, Path]:
    """Monkey-patch categorizer.PROMPT_VERSION/PATH y devuelve los originales."""
    original_v = cat_module.PROMPT_VERSION
    original_p = cat_module.PROMPT_PATH
    cat_module.PROMPT_VERSION = version
    cat_module.PROMPT_PATH = path
    return original_v, original_p


def restore_prompt(version: str, path: Path) -> None:
    cat_module.PROMPT_VERSION = version
    cat_module.PROMPT_PATH = path


def print_text_summary(
    metrics: dict, stability: dict, args: argparse.Namespace,
    deployment: str, prompt_path: Path,
) -> None:
    print(f"[meta] prompt_version          = {args.prompt_version}")
    print(f"[meta] prompt_path             = {prompt_path.name}")
    print(f"[meta] fixture                 = {args.fixture}")
    print(f"[meta] runs                    = {args.runs}")
    print(f"[meta] deployment              = {deployment}")
    print(f"[meta] N transactions          = {metrics['n']}")
    print(f"[meta] critical merchants      = {metrics['critical_merchant_count']}")
    print()
    print(f"[gate AC-18] L1 accuracy                       = {metrics['l1_accuracy']:.4f}  (target=1.0000)")
    print(f"[gate AC-18] L1 macro F1                       = {metrics['l1_macro_f1']:.4f}  (target>=0.99)")
    print(f"[gate AC-18] L2 exact match                    = {metrics['l2_exact_match']:.4f}  (target>=0.98)")
    merchant_acc = metrics['merchant_normalized_exact_accuracy']
    print(f"[gate AC-18] merchant_normalized exact         = {merchant_acc:.4f}  (target>=0.95)")
    print(f"[gate AC-18] city exact match                  = {metrics['city_exact_match']:.4f}")
    print(f"[gate AC-18] critical merchant regressions     = {metrics['critical_merchant_regressions']}  (target=0)")
    print()
    if metrics['critical_merchant_regression_details']:
        print("[CRITICAL REGRESSIONS]")
        for d in metrics['critical_merchant_regression_details']:
            print(f"  #{d['index']:>2} {d['descripcion']!r}")
            print(f"      expected: {d['expected_merchant']!r}")
            print(f"      predict.: {d['predicted_merchant']!r}")
        print()
    print("[drift distribution]")
    for drift_type, count in sorted(metrics['drift_distribution'].items(), key=lambda x: -x[1]):
        print(f"  {drift_type:<40} {count:>3}")
    print()
    if stability['applicable']:
        print(f"[stability across {stability['n_runs']} runs]")
        print(f"  fully stable transactions               = {stability['fully_stable_count']}/{stability['n_tx']}")
        print(f"  unstable L1                             = {stability['unstable_l1_count']}")
        print(f"  unstable L2                             = {stability['unstable_l2_count']}")
        print(f"  unstable merchant_normalized            = {stability['unstable_merchant_count']}")
        print(f"  unstable city                           = {stability['unstable_city_count']}")
        if stability['per_tx_instability']:
            print("  detailed instability per tx (first 5):")
            for inst in stability['per_tx_instability'][:5]:
                print(f"    #{inst['index']} merchants={inst['merchant_unique']} L1={inst['l1_unique']}")
        print()
    print("[per-class L1]")
    print(f"  {'class':<35} {'support':>7} {'tp':>4} {'fp':>4} {'fn':>4} {'prec':>6} {'rec':>6} {'f1':>6}")
    for name, stats in metrics['per_class_l1'].items():
        print(
            f"  {name:<35} {stats['support']:>7d} {stats['tp']:>4d} "
            f"{stats['fp']:>4d} {stats['fn']:>4d} "
            f"{stats['precision']:>6.3f} {stats['recall']:>6.3f} {stats['f1']:>6.3f}"
        )


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extended Categorizer prompt quality evaluator (TBH.14)"
    )
    parser.add_argument("--prompt-version", default=cat_module.PROMPT_VERSION,
                        choices=["v1", "v2"])
    parser.add_argument("--prompt-path", default=None,
                        help="Default: prompts/categorizer_{version}.md")
    parser.add_argument("--fixture", default="enero", choices=list(FIXTURES.keys()))
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--output", default=None,
                        help="Path to write JSON result (optional)")
    args = parser.parse_args()

    if args.prompt_path:
        prompt_path = Path(args.prompt_path).resolve()
    else:
        prompt_path = PROMPTS_DIR / f"categorizer_{args.prompt_version}.md"
    if not prompt_path.exists():
        sys.exit(f"prompt path does not exist: {prompt_path}")

    extractor_path, gt_path = FIXTURES[args.fixture]
    if not extractor_path.exists() or not gt_path.exists():
        sys.exit(f"fixture files missing: {extractor_path} or {gt_path}")

    settings = get_settings()
    if not settings.foundry.project_endpoint:
        sys.exit("foundry.project_endpoint empty in config")

    raw = load_raw(extractor_path)
    truth_items = load_ground_truth(gt_path)
    assert len(raw) == len(truth_items), (
        f"raw ({len(raw)}) and ground truth ({len(truth_items)}) length mismatch"
    )

    original_v, original_p = patch_prompt(args.prompt_version, prompt_path)
    try:
        runs: list[list[dict]] = []
        for run_idx in range(args.runs):
            print(f"[run {run_idx + 1}/{args.runs}] calling Foundry...", file=sys.stderr)
            run = await run_categorizer_once(
                raw, settings.foundry.deployment_mini,
                settings.foundry.project_endpoint,
            )
            runs.append(run)
    finally:
        restore_prompt(original_v, original_p)

    metrics = compute_metrics(truth_items, runs[0])
    stability = compute_stability(runs)

    print_text_summary(
        metrics, stability, args,
        settings.foundry.deployment_mini, prompt_path,
    )

    if args.output:
        output_path = Path(args.output).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        full_result = {
            "_meta": {
                "task": "TBH.14 evaluador extendido",
                "prompt_version": args.prompt_version,
                "prompt_path": str(prompt_path),
                "fixture": args.fixture,
                "extractor_path": str(extractor_path),
                "ground_truth_path": str(gt_path),
                "deployment": settings.foundry.deployment_mini,
                "n_runs": args.runs,
                "generated_at": datetime.now(timezone.utc).isoformat(),
            },
            "first_run_metrics": metrics,
            "stability": stability,
            "all_runs": [
                [
                    {
                        "l1": r["l1"].value,
                        "l2": r["l2"],
                        "merchant": r["merchant"],
                        "city": r["city"],
                    }
                    for r in run
                ]
                for run in runs
            ],
        }
        output_path.write_text(
            json.dumps(full_result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"\n[output] written to {output_path}")


if __name__ == "__main__":
    asyncio.run(main())
