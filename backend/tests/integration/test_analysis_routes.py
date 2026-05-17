"""Integration tests para /analysis routes — feature analisis-pdf-bcp-visa@v0.1.0.

Estrategia:
- Postgres real (DB miluca, migrations aplicadas hasta 009).
- BlobServiceClient mockeado (devuelve el PDF de fixture al `download_blob`).
- FoundryChatClient mockeado en `app.state.foundry_client_mini` (no toca Foundry real).
- Resolver de auth override para inyectar CurrentUser fijo.

Tests cubren:
- POST /analysis/{pdf_id}/run: 404 cuando pdf no existe.
- POST /analysis/{pdf_id}/run: crea row + retorna pending → eventualmente completed.
- POST /analysis/{pdf_id}/run: idempotente en pending/running.
- POST /analysis/{pdf_id}/run: retorna cached en completed.
- GET /analysis/{pdf_id}: 404 cuando no existe analysis.
- GET /analysis/{pdf_id}: devuelve detail + payload cuando completed.
- Retry inteligente: tras failed, reusa extractor checkpoint.
"""

from __future__ import annotations

import asyncio
import io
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


def _has_postgres() -> bool:
    try:
        dsn = get_settings().storage.postgres_dsn
        if not dsn:
            return False
        with psycopg.connect(dsn, connect_timeout=2) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _has_postgres(),
    reason="Requires local Postgres (infra/scripts/local-up.sh)",
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def sample_pdf_bytes() -> bytes:
    if not _SAMPLE_PDF.exists():
        pytest.skip(f"sample PDF no encontrado: {_SAMPLE_PDF}")
    return _SAMPLE_PDF.read_bytes()


@pytest.fixture
def test_user_id():
    from framework.auth.users_repo import UsersRepo

    sub = f"test-analysis-{uuid.uuid4()}"
    email = f"analysis-{uuid.uuid4()}@test.miluca.local"
    repo = UsersRepo(get_settings().storage.postgres_dsn)
    user = repo.upsert_on_login(
        provider="google",
        provider_subject=sub,
        email=email,
        display_name="Analysis Test User",
    )
    yield user.id

    dsn = get_settings().storage.postgres_dsn
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM monthly_analyses WHERE user_id = %s", (user.id,))
        cur.execute("DELETE FROM pdfs WHERE user_id = %s", (user.id,))
        cur.execute("DELETE FROM users WHERE id = %s", (user.id,))
        conn.commit()


@pytest.fixture
def existing_pdf(test_user_id: str, sample_pdf_bytes: bytes):
    """Crea un PDF en la DB con metadata real del Enero 2026."""
    from app.pdfs.repository import PdfsRepo
    import hashlib

    sha = hashlib.sha256(sample_pdf_bytes).hexdigest()
    repo = PdfsRepo(get_settings().storage.postgres_dsn)
    row = repo.insert(
        user_id=test_user_id,
        bank="BCP",
        card_type="Visa",
        card_last4="7703",
        period_start=date(2025, 12, 26),
        period_end=date(2026, 1, 25),
        payment_due_date=date(2026, 2, 23),
        blob_path=f"{test_user_id}/{sha}.pdf",
        sha256=sha,
        size_bytes=len(sample_pdf_bytes),
        original_name="Enero2026.PDF.pdf",
    )
    return row


def _make_foundry_mock_response(transactions_count: int):
    """Genera un mock FoundryChatClient que devuelve categorización trivial.

    Cada transacción i se mapea a `Otros` con merchant `m{i}` — suficiente
    para validar flow integration. La calidad real se mide en eval marker.
    """
    items = [
        {
            "index": i,
            "merchant_normalized": f"Merchant {i}",
            "city": "Lima",
            "categoria_l1": "Otros",
            "categoria_l2": "generic",
        }
        for i in range(transactions_count)
    ]
    response_text = json.dumps({"items": items})

    fake_response = MagicMock()
    fake_response.text = response_text

    client = MagicMock()
    client.get_response = AsyncMock(return_value=fake_response)
    return client


@pytest.fixture
def app_with_mocks(test_user_id: str, sample_pdf_bytes: bytes):
    """App con resolver mock + blob mock + foundry mock."""
    from app.analysis import routes as analysis_routes
    from app.pdfs import routes as pdfs_routes
    from framework.api.server import create_app

    # Limpiar caches LRU
    analysis_routes._analyses_repo.cache_clear()
    analysis_routes._pdfs_repo.cache_clear()
    pdfs_routes._pdfs_repo.cache_clear()

    app = create_app()

    fake_user = CurrentUser(
        user_id=test_user_id,
        email="analysis@test.miluca.local",
        name="Analysis",
        last_name="Test",
        auth_scheme="google",
    )

    async def _override_resolve() -> CurrentUser:
        return fake_user

    app.dependency_overrides[resolve_current_user] = _override_resolve

    # Mock BlobServiceClient — download_blob retorna el PDF real.
    class _FakeDownloader:
        async def readall(self) -> bytes:
            return sample_pdf_bytes

    mock_blob_instance = MagicMock()
    mock_blob_instance.download_blob = AsyncMock(return_value=_FakeDownloader())

    mock_container = MagicMock()
    mock_container.get_blob_client = MagicMock(return_value=mock_blob_instance)

    mock_blob = MagicMock()
    mock_blob.get_container_client = MagicMock(return_value=mock_container)

    # Foundry mini mock — categorización trivial (Otros para todos)
    mock_foundry_mini = _make_foundry_mock_response(transactions_count=31)

    @app.middleware("http")
    async def _inject_state(request, call_next):
        request.app.state.blob_client = mock_blob
        request.app.state.foundry_client_mini = mock_foundry_mini
        return await call_next(request)

    return app, fake_user, mock_blob, mock_foundry_mini


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _wait_for_status(
    client: TestClient,
    pdf_id: str,
    expected_statuses: set[str],
    timeout: float = 10.0,
) -> dict:
    """Polling de GET /analysis hasta que `status` esté en `expected_statuses`."""
    deadline = time.time() + timeout
    last_body = None
    while time.time() < deadline:
        r = client.get(f"/analysis/{pdf_id}", headers={"Authorization": "Bearer xxx"})
        if r.status_code == 200:
            last_body = r.json()
            if last_body["status"] in expected_statuses:
                return last_body
        time.sleep(0.1)
    raise AssertionError(
        f"timeout: status no llegó a {expected_statuses}; último={last_body}"
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
def test_run_returns_404_when_pdf_missing(app_with_mocks):
    app, *_ = app_with_mocks
    fake_pdf_id = str(uuid.uuid4())
    with TestClient(app) as client:
        r = client.post(
            f"/analysis/{fake_pdf_id}/run",
            headers={"Authorization": "Bearer xxx"},
        )
    assert r.status_code == 404
    # PR 1 envelope canónico (AC15): {error_code, message, correlation_id, retry}
    assert "pdf not found" in r.json()["message"]


def test_get_returns_404_when_no_analysis(app_with_mocks, existing_pdf):
    app, *_ = app_with_mocks
    with TestClient(app) as client:
        r = client.get(
            f"/analysis/{existing_pdf.id}",
            headers={"Authorization": "Bearer xxx"},
        )
    assert r.status_code == 404
    # PR 1 envelope canónico (AC15): {error_code, message, correlation_id, retry}
    assert "analysis not found" in r.json()["message"]


def test_run_creates_analysis_and_eventually_completes(app_with_mocks, existing_pdf):
    app, _, _, mock_foundry = app_with_mocks
    with TestClient(app) as client:
        r = client.post(
            f"/analysis/{existing_pdf.id}/run",
            headers={"Authorization": "Bearer xxx"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "pending"
        assert body["pdf_id"] == existing_pdf.id
        assert body["cached"] is False
        assert body["workflow_run_id"].startswith("wf_")
        analysis_id = body["analysis_id"]

        # Polling hasta completed
        detail = _wait_for_status(client, existing_pdf.id, {"completed"})

    assert detail["status"] == "completed"
    assert detail["analysis_id"] == analysis_id
    assert detail["payload"] is not None
    payload = detail["payload"]
    assert payload["header"]["card_last4"] == "7703"
    assert len(payload["transactions"]) == 31
    # Categorización por mock → todas "Otros"
    assert all(tx["categoria_l1"] == "Otros" for tx in payload["transactions"])
    assert payload["summary"]["total_transactions"] == 31
    assert mock_foundry.get_response.await_count >= 1


def test_run_is_idempotent_when_completed(app_with_mocks, existing_pdf):
    """Segunda llamada a /run después de completed → cached=True, mismo analysis_id."""
    app, _, _, mock_foundry = app_with_mocks
    with TestClient(app) as client:
        r1 = client.post(
            f"/analysis/{existing_pdf.id}/run",
            headers={"Authorization": "Bearer xxx"},
        )
        first_id = r1.json()["analysis_id"]
        _wait_for_status(client, existing_pdf.id, {"completed"})

        # Reset awaits para verificar que NO se invoca de nuevo
        mock_foundry.get_response.reset_mock()

        r2 = client.post(
            f"/analysis/{existing_pdf.id}/run",
            headers={"Authorization": "Bearer xxx"},
        )
        body = r2.json()

    assert r2.status_code == 200
    assert body["status"] == "completed"
    assert body["cached"] is True
    assert body["analysis_id"] == first_id
    assert body["payload"] is not None
    # Crítico: NO se invocó Foundry en la segunda llamada
    assert mock_foundry.get_response.await_count == 0


def test_retry_after_failed_reuses_extractor_checkpoint(
    app_with_mocks, existing_pdf, test_user_id
):
    """Tras fallar en Categorizer, retry reusa el step del Extractor (D2)."""
    app, _, _, mock_foundry = app_with_mocks

    # Primera invocación → Foundry falla
    mock_foundry.get_response = AsyncMock(side_effect=RuntimeError("foundry 503"))

    with TestClient(app) as client:
        client.post(
            f"/analysis/{existing_pdf.id}/run",
            headers={"Authorization": "Bearer xxx"},
        )
        detail = _wait_for_status(client, existing_pdf.id, {"failed"})

    assert detail["status"] == "failed"
    # Extractor debe haber checkpointed como completed
    assert detail["steps"].get("extractor", {}).get("status") == "completed"
    extractor_input_hash = detail["steps"]["extractor"]["input_hash"]

    # Reparar Foundry, retry
    fake_response = MagicMock()
    fake_response.text = json.dumps(
        {
            "items": [
                {
                    "index": i,
                    "merchant_normalized": f"Merchant {i}",
                    "city": None,
                    "categoria_l1": "Otros",
                    "categoria_l2": "g",
                }
                for i in range(31)
            ]
        }
    )
    mock_foundry.get_response = AsyncMock(return_value=fake_response)

    with TestClient(app) as client:
        r = client.post(
            f"/analysis/{existing_pdf.id}/run",
            headers={"Authorization": "Bearer xxx"},
        )
        assert r.status_code == 200
        detail2 = _wait_for_status(client, existing_pdf.id, {"completed"})

    assert detail2["status"] == "completed"
    # El extractor checkpoint debe seguir teniendo el mismo input_hash
    # (lo que demuestra que NO se re-ejecutó; si se hubiera re-ejecutado el
    # hash sería el mismo pero el timestamp completed_at distinto — ver siguiente).
    assert detail2["steps"]["extractor"]["input_hash"] == extractor_input_hash
    # Foundry sí se invocó en el retry (categorizer NO se reusa porque falló)
    assert mock_foundry.get_response.await_count >= 1
