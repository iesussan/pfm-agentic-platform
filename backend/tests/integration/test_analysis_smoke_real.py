"""Smoke E2E real — feature analisis-pdf-bcp-visa@v0.1.0.

**Marker**: `foundry_real` — opt-in. Requiere:
- `az login` activo (DefaultAzureCredential).
- Postgres local arriba (DB miluca, migrations hasta 009).
- `[foundry].project_endpoint` configurado en local.toml.

Lo que valida (path completo):
1. POST /analysis/{pdf_id}/run → status pending.
2. Workflow async ejecuta: Extractor (real, pdfplumber) → Categorizer (real, gpt-5.4-mini).
3. Postgres persiste status=completed con payload + steps.
4. GET /analysis/{pdf_id} → payload con header + 31 transacciones categorizadas + summary.
5. F1 macro sobre categoria_l1 ≥ 0.95 contra ground truth.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import psycopg
import pytest
from fastapi.testclient import TestClient

from framework.api.dependencies import resolve_current_user
from framework.auth.current_user import CurrentUser
from framework.config import get_settings


_SAMPLE_PDF = (
    Path(__file__).resolve().parents[3] / "examples" / "visa" / "Enero2026.PDF.pdf"
)

_GROUND_TRUTH_PATH = (
    Path(__file__).resolve().parents[3]
    / "FEATURES/analisis-pdf-bcp-visa/fixtures/categorizer_ground_truth.json"
)


def _f1_macro(y_true: list[str], y_pred: list[str]) -> float:
    classes = set(y_true) | set(y_pred)
    f1s = []
    for cls in classes:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == cls and p == cls)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != cls and p == cls)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == cls and p != cls)
        if tp + fp == 0 or tp + fn == 0:
            f1 = 0.0
        else:
            precision = tp / (tp + fp)
            recall = tp / (tp + fn)
            f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        f1s.append(f1)
    return sum(f1s) / len(f1s) if f1s else 0.0


@pytest.mark.foundry_real
def test_e2e_analysis_with_real_foundry():
    if not _SAMPLE_PDF.exists():
        pytest.skip(f"sample PDF no encontrado: {_SAMPLE_PDF}")

    settings = get_settings()
    if not settings.foundry.project_endpoint:
        pytest.skip("foundry.project_endpoint no configurado")

    # ── Fixtures DB user + pdf ──
    from app.pdfs.repository import PdfsRepo
    from framework.auth.users_repo import UsersRepo
    import hashlib

    dsn = settings.storage.postgres_dsn
    users_repo = UsersRepo(dsn)
    pdfs_repo = PdfsRepo(dsn)

    user = users_repo.upsert_on_login(
        provider="google",
        provider_subject=f"smoke-{uuid.uuid4()}",
        email=f"smoke-{uuid.uuid4()}@test.miluca.local",
        display_name="Smoke E2E",
    )

    pdf_bytes = _SAMPLE_PDF.read_bytes()
    sha = hashlib.sha256(pdf_bytes).hexdigest()
    pdf = pdfs_repo.insert(
        user_id=user.id,
        bank="BCP",
        card_type="Visa",
        card_last4="7703",
        period_start=date(2025, 12, 26),
        period_end=date(2026, 1, 25),
        payment_due_date=date(2026, 2, 23),
        blob_path=f"{user.id}/{sha}.pdf",
        sha256=sha,
        size_bytes=len(pdf_bytes),
        original_name="Enero2026.PDF.pdf",
    )

    try:
        # ── App con mocks de blob + auth, Foundry REAL ──
        from app.analysis import routes as analysis_routes
        from app.pdfs import routes as pdfs_routes
        from framework.api.server import create_app

        analysis_routes._analyses_repo.cache_clear()
        analysis_routes._pdfs_repo.cache_clear()
        pdfs_routes._pdfs_repo.cache_clear()

        app = create_app()

        fake_user = CurrentUser(
            user_id=user.id,
            email=user.email,
            name="Smoke",
            last_name="E2E",
            auth_scheme="google",
        )

        async def _override_resolve() -> CurrentUser:
            return fake_user

        app.dependency_overrides[resolve_current_user] = _override_resolve

        class _FakeDownloader:
            async def readall(self) -> bytes:
                return pdf_bytes

        mock_blob_instance = MagicMock()
        mock_blob_instance.download_blob = AsyncMock(return_value=_FakeDownloader())
        mock_container = MagicMock()
        mock_container.get_blob_client = MagicMock(return_value=mock_blob_instance)
        mock_blob = MagicMock()
        mock_blob.get_container_client = MagicMock(return_value=mock_container)

        # ── Foundry REAL: usar el cliente que el lifespan habría montado ──
        from agent_framework.foundry import FoundryChatClient
        from azure.identity.aio import DefaultAzureCredential

        credential = DefaultAzureCredential()
        foundry_mini = FoundryChatClient(
            project_endpoint=settings.foundry.project_endpoint,
            model=settings.foundry.deployment_mini,
            credential=credential,
        )

        @app.middleware("http")
        async def _inject(request, call_next):
            request.app.state.blob_client = mock_blob
            request.app.state.foundry_client_mini = foundry_mini
            return await call_next(request)

        # ── POST /run ──
        with TestClient(app) as client:
            r = client.post(
                f"/analysis/{pdf.id}/run",
                headers={"Authorization": "Bearer xxx"},
            )
            assert r.status_code == 200, r.text
            body = r.json()
            print(f"\n[E2E] POST /run → status={body['status']} analysis_id={body['analysis_id']}")
            assert body["status"] == "pending"

            # Polling
            deadline = time.time() + 60
            detail = None
            while time.time() < deadline:
                r = client.get(
                    f"/analysis/{pdf.id}", headers={"Authorization": "Bearer xxx"}
                )
                detail = r.json()
                print(f"[E2E] GET → status={detail['status']}")
                if detail["status"] in ("completed", "failed"):
                    break
                time.sleep(1)

            assert detail is not None
            assert detail["status"] == "completed", (
                f"workflow no completó: {detail.get('error_message')}"
            )

        # ── Validar payload ──
        payload = detail["payload"]
        assert payload["header"]["card_last4"] == "7703"
        assert payload["header"]["pago_total_soles"] == "2000.14"
        assert len(payload["transactions"]) == 31
        assert payload["summary"]["total_transactions"] == 31

        # F1 vs ground truth
        gt_data = json.loads(_GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
        y_true = [item["categoria_l1"] for item in gt_data["expected"]]
        y_pred = [tx["categoria_l1"] for tx in payload["transactions"]]
        f1 = _f1_macro(y_true, y_pred)
        accuracy = sum(1 for t, p in zip(y_true, y_pred) if t == p) / len(y_true)
        print(f"\n[E2E] F1={f1:.3f} accuracy={accuracy:.3f}")
        assert f1 >= 0.95, f"F1={f1:.3f} debajo del threshold"

        print(
            f"\n[E2E] ✅ Path completo OK:"
            f"\n  - Extractor: 31 tx + 13 campos header"
            f"\n  - Categorizer: F1={f1:.3f} (mini={settings.foundry.deployment_mini})"
            f"\n  - Persistencia: status=completed, payload + steps en monthly_analyses"
        )

    finally:
        # Cleanup
        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM monthly_analyses WHERE user_id = %s", (user.id,))
            cur.execute("DELETE FROM pdfs WHERE user_id = %s", (user.id,))
            cur.execute("DELETE FROM users WHERE id = %s", (user.id,))
            conn.commit()
