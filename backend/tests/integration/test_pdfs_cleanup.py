"""Integration tests para el endpoint test-only /pdfs/_test/cleanup (qa-e2e T1.8).

Cubre:
- test_cleanup_returns_404_with_oauth_resolver — config local (resolver productivo) → 404
- test_cleanup_hard_deletes_pdfs_with_test_resolver — config con test_resolver → 204 + filas borradas

Estrategia: monkeypatch `get_settings().auth.resolver` para simular cada config
sin tener que rebootear el server con MILUCA_CONFIG_PATH distinta.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import psycopg
import pytest
from fastapi.testclient import TestClient

from framework.api.dependencies import resolve_current_user
from framework.auth.current_user import CurrentUser
from framework.config import get_settings


_SAMPLE_PDF = Path(__file__).resolve().parents[3] / "examples" / "visa" / "Enero2026.PDF.pdf"
_TEST_RESOLVER_DOTTED = "framework.auth.test_resolver:resolve_test_user"
_OAUTH_RESOLVER_DOTTED = "framework.auth.oauth_resolver:resolve_oauth_user"


def _has_postgres() -> bool:
    try:
        dsn = get_settings().storage.postgres_dsn
        if not dsn:
            return False
        with psycopg.connect(dsn, connect_timeout=2) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
        return True
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(
    not _has_postgres(),
    reason="Requires local Postgres",
)


@pytest.fixture
def sample_pdf_bytes() -> bytes:
    if not _SAMPLE_PDF.exists():
        pytest.skip(f"sample PDF no encontrado: {_SAMPLE_PDF}")
    return _SAMPLE_PDF.read_bytes()


@pytest.fixture
def test_user_id():
    """Crea user dedicado al test + cleanup al final."""
    sub = f"test-cleanup-{uuid.uuid4()}"
    email = f"cleanup-{uuid.uuid4()}@test.miluca.local"

    from framework.auth.users_repo import UsersRepo
    repo = UsersRepo(get_settings().storage.postgres_dsn)
    user = repo.upsert_on_login(
        provider="google",
        provider_subject=sub,
        email=email,
        display_name="Cleanup Test User",
    )

    yield user.id

    dsn = get_settings().storage.postgres_dsn
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM pdfs WHERE user_id = %s", (user.id,))
        cur.execute("DELETE FROM users WHERE id = %s", (user.id,))
        conn.commit()


@pytest.fixture
def app_with_mocks(test_user_id: str):
    from app.pdfs import routes as pdfs_routes
    from framework.api.server import create_app

    pdfs_routes._pdfs_repo.cache_clear()

    app = create_app()

    fake_user = CurrentUser(
        user_id=test_user_id,
        email="cleanup@test.miluca.local",
        name="Cleanup",
        last_name="User",
        auth_scheme="test",
    )

    async def _override_resolve() -> CurrentUser:
        return fake_user

    app.dependency_overrides[resolve_current_user] = _override_resolve

    # Mock blob — get_container_client/get_blob_client sync, upload_blob/delete_blob async
    mock_blob_instance = MagicMock()
    mock_blob_instance.upload_blob = AsyncMock(return_value=None)
    mock_blob_instance.delete_blob = AsyncMock(return_value=None)

    mock_container = MagicMock()
    mock_container.get_blob_client = MagicMock(return_value=mock_blob_instance)

    mock_blob = MagicMock()
    mock_blob.get_container_client = MagicMock(return_value=mock_container)
    mock_blob.url = "http://127.0.0.1:10000/devstoreaccount1/"
    mock_blob.account_name = "devstoreaccount1"

    @app.middleware("http")
    async def _inject_blob(request, call_next):
        request.app.state.blob_client = mock_blob
        return await call_next(request)

    return app, fake_user, mock_blob_instance


# ---------------------------------------------------------------------------
# T1.8.1 — Guard runtime
# ---------------------------------------------------------------------------
def test_cleanup_returns_404_with_oauth_resolver(app_with_mocks, monkeypatch) -> None:
    """Con config productiva (oauth_resolver) el endpoint responde 404."""
    app, _, _ = app_with_mocks

    # Forzar que get_settings retorne resolver productivo.
    settings = get_settings()
    monkeypatch.setattr(settings.auth, "resolver", _OAUTH_RESOLVER_DOTTED)

    with TestClient(app) as client:
        response = client.post("/pdfs/_test/cleanup", headers={"Authorization": "Bearer x"})

    assert response.status_code == 404
    # PR 1 envelope canónico (AC15): {error_code, message, correlation_id, retry}
    body = response.json()
    assert body["error_code"] == "http.404"
    assert body["message"] == "not found"
    assert body["retry"] is False
    assert "correlation_id" in body


# ---------------------------------------------------------------------------
# T1.8.2 — Hard delete con test resolver activo
# ---------------------------------------------------------------------------
def test_cleanup_hard_deletes_pdfs_with_test_resolver(
    app_with_mocks, sample_pdf_bytes, test_user_id, monkeypatch
) -> None:
    """Con resolver test activo: upload 2 PDFs, POST cleanup, GET vacío, DB row count = 0."""
    app, _, mock_blob_instance = app_with_mocks

    settings = get_settings()
    monkeypatch.setattr(settings.auth, "resolver", _TEST_RESOLVER_DOTTED)

    with TestClient(app) as client:
        # 1. Upload 2 PDFs (mismo bytes → segundo es dedup, pero hay 1 fila)
        r1 = client.post(
            "/pdfs",
            files={"file": ("a.pdf", sample_pdf_bytes, "application/pdf")},
            headers={"Authorization": "Bearer x"},
        )
        assert r1.status_code == 200, r1.text

        # Subir un segundo PDF "distinto" — generamos con bytes alterados
        alt_bytes = sample_pdf_bytes[:-1] + b"\x00"  # cambia ultimo byte → SHA distinto
        r2 = client.post(
            "/pdfs",
            files={"file": ("b.pdf", alt_bytes, "application/pdf")},
            headers={"Authorization": "Bearer x"},
        )
        # b.pdf puede fallar magic bytes; si pasa son 2, si no son 1. Tomamos lo que pase.
        expected_count = 2 if r2.status_code == 200 else 1

        # Verificar count antes del cleanup
        rlist = client.get("/pdfs", headers={"Authorization": "Bearer x"})
        assert rlist.status_code == 200
        assert rlist.json()["total"] == expected_count

        # 2. POST cleanup
        rclean = client.post("/pdfs/_test/cleanup", headers={"Authorization": "Bearer x"})
        assert rclean.status_code == 204

        # 3. GET vacío
        rlist2 = client.get("/pdfs", headers={"Authorization": "Bearer x"})
        assert rlist2.status_code == 200
        assert rlist2.json()["total"] == 0
        assert rlist2.json()["items"] == []

        # 4. DB row count = 0
        with psycopg.connect(settings.storage.postgres_dsn) as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM pdfs WHERE user_id = %s", (test_user_id,))
            row = cur.fetchone()
            assert row[0] == 0

        # 5. delete_blob fue invocado para cada blob_path
        assert mock_blob_instance.delete_blob.call_count == expected_count
