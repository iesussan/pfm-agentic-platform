"""Integration tests para /pdfs routes.

Estrategia:
- Postgres real (DB miluca, migrations aplicadas).
- BlobServiceClient mockeado (no toca Azurite real, controlamos comportamiento).
- Resolver de auth override para inyectar CurrentUser fijo.
- Tests verifican: validations (400/413), dedup, list/get/delete + RLS via repo.
"""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import psycopg
import pytest
from fastapi.testclient import TestClient

from framework.api.dependencies import resolve_current_user
from framework.auth.current_user import CurrentUser
from framework.config import get_settings


_SAMPLE_PDF = Path(__file__).resolve().parents[3] / "examples" / "visa" / "Enero2026.PDF.pdf"

# Si no podemos conectar al postgres local, skip todo
def _has_postgres() -> bool:
    try:
        dsn = get_settings().storage.postgres_dsn
        if not dsn:
            return False
        with psycopg.connect(dsn, connect_timeout=2) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return True
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(
    not _has_postgres(),
    reason="Requires local Postgres (infra/scripts/local-up.sh)",
)


@pytest.fixture
def sample_pdf_bytes() -> bytes:
    if not _SAMPLE_PDF.exists():
        pytest.skip(f"sample PDF no encontrado: {_SAMPLE_PDF}")
    return _SAMPLE_PDF.read_bytes()


@pytest.fixture
def test_user_id() -> str:
    """Crea user dedicado al test + cleanup al final."""
    sub = f"test-pdfs-{uuid.uuid4()}"
    email = f"pdfs-{uuid.uuid4()}@test.miluca.local"

    from framework.auth.users_repo import UsersRepo
    repo = UsersRepo(get_settings().storage.postgres_dsn)
    user = repo.upsert_on_login(
        provider="google",
        provider_subject=sub,
        email=email,
        display_name="PDF Test User",
    )

    yield user.id

    # cleanup: borrar PDFs + user
    dsn = get_settings().storage.postgres_dsn
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM pdfs WHERE user_id = %s", (user.id,))
        cur.execute("DELETE FROM users WHERE id = %s", (user.id,))
        conn.commit()


@pytest.fixture
def app_with_mocks(test_user_id: str):
    """Crea app con resolver mock + blob_client mock."""
    from app.pdfs import routes as pdfs_routes
    from framework.api.server import create_app

    # Limpiar cache del PdfsRepo entre tests
    pdfs_routes._pdfs_repo.cache_clear()

    app = create_app()

    fake_user = CurrentUser(
        user_id=test_user_id,
        email="pdfs@test.miluca.local",
        name="PDF",
        last_name="Test",
        auth_scheme="google",
    )

    async def _override_resolve() -> CurrentUser:
        return fake_user

    app.dependency_overrides[resolve_current_user] = _override_resolve

    # Mock BlobServiceClient. Notar:
    # - `get_container_client` y `get_blob_client` son métodos SYNC en azure-storage-blob.aio
    #   (retornan instancia del client; los métodos del client sí son async).
    # - `upload_blob` es async → AsyncMock.
    mock_blob_instance = MagicMock()
    mock_blob_instance.upload_blob = AsyncMock(return_value=None)

    mock_container = MagicMock()
    mock_container.get_blob_client = MagicMock(return_value=mock_blob_instance)

    mock_blob = MagicMock()
    mock_blob.get_container_client = MagicMock(return_value=mock_container)
    mock_blob.url = "http://127.0.0.1:10000/devstoreaccount1/"
    mock_blob.account_name = "devstoreaccount1"

    return app, fake_user, mock_blob, mock_blob_instance


def _attach_blob_state(app, mock_blob) -> None:
    """Asigna mock_blob a app.state.blob_client (simula lo que hace lifespan)."""
    @app.middleware("http")
    async def _inject_blob(request, call_next):
        request.app.state.blob_client = mock_blob
        return await call_next(request)


def test_upload_valid_pdf_returns_200(app_with_mocks, sample_pdf_bytes) -> None:
    app, _, mock_blob, mock_blob_instance = app_with_mocks
    _attach_blob_state(app, mock_blob)

    with TestClient(app) as client:
        response = client.post(
            "/pdfs",
            files={"file": ("Enero2026.PDF.pdf", sample_pdf_bytes, "application/pdf")},
            headers={"Authorization": "Bearer xxx"},
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["bank"] == "BCP"
    assert body["card_type"] == "Visa"
    assert body["status"] == "uploaded"
    assert body["original_name"] == "Enero2026.PDF.pdf"
    assert len(body["sha256"]) == 64
    assert body["size_bytes"] > 0
    mock_blob_instance.upload_blob.assert_awaited_once()


def test_upload_non_pdf_returns_400(app_with_mocks) -> None:
    app, _, mock_blob, _ = app_with_mocks
    _attach_blob_state(app, mock_blob)

    with TestClient(app) as client:
        response = client.post(
            "/pdfs",
            files={"file": ("note.txt", b"hello world", "text/plain")},
            headers={"Authorization": "Bearer xxx"},
        )

    assert response.status_code == 400
    # PR 1 envelope canónico (AC15): {error_code, message, correlation_id, retry}
    assert "Content-Type" in response.json()["message"]


def test_upload_pdf_without_magic_bytes_returns_400(app_with_mocks) -> None:
    app, _, mock_blob, _ = app_with_mocks
    _attach_blob_state(app, mock_blob)

    fake_pdf = b"NOT-A-PDF" + b"\x00" * 100

    with TestClient(app) as client:
        response = client.post(
            "/pdfs",
            files={"file": ("fake.pdf", fake_pdf, "application/pdf")},
            headers={"Authorization": "Bearer xxx"},
        )

    assert response.status_code == 400
    # PR 1 envelope canónico (AC15): {error_code, message, correlation_id, retry}
    assert "magic bytes" in response.json()["message"].lower()


def test_upload_oversize_returns_413(app_with_mocks) -> None:
    app, _, mock_blob, _ = app_with_mocks
    _attach_blob_state(app, mock_blob)

    huge = b"%PDF-1.4\n" + b"\x00" * (11 * 1024 * 1024)

    with TestClient(app) as client:
        response = client.post(
            "/pdfs",
            files={"file": ("huge.pdf", huge, "application/pdf")},
            headers={"Authorization": "Bearer xxx"},
        )

    assert response.status_code == 413


def test_upload_dedup_returns_existing(app_with_mocks, sample_pdf_bytes) -> None:
    app, _, mock_blob, mock_blob_instance = app_with_mocks
    _attach_blob_state(app, mock_blob)

    with TestClient(app) as client:
        r1 = client.post(
            "/pdfs",
            files={"file": ("Enero2026.PDF.pdf", sample_pdf_bytes, "application/pdf")},
            headers={"Authorization": "Bearer xxx"},
        )
        r2 = client.post(
            "/pdfs",
            files={"file": ("Enero2026.PDF.pdf", sample_pdf_bytes, "application/pdf")},
            headers={"Authorization": "Bearer xxx"},
        )

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"], "dedup debe retornar mismo id"
    # blob upload solo se invocó una vez (la primera)
    assert mock_blob_instance.upload_blob.await_count == 1


def test_list_pdfs_returns_user_pdfs(app_with_mocks, sample_pdf_bytes) -> None:
    app, _, mock_blob, _ = app_with_mocks
    _attach_blob_state(app, mock_blob)

    with TestClient(app) as client:
        client.post(
            "/pdfs",
            files={"file": ("Enero2026.PDF.pdf", sample_pdf_bytes, "application/pdf")},
            headers={"Authorization": "Bearer xxx"},
        )
        response = client.get("/pdfs", headers={"Authorization": "Bearer xxx"})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 1
    assert len(body["items"]) >= 1
    assert body["items"][0]["bank"] == "BCP"


def test_get_pdf_by_id(app_with_mocks, sample_pdf_bytes) -> None:
    app, _, mock_blob, _ = app_with_mocks
    _attach_blob_state(app, mock_blob)

    with TestClient(app) as client:
        upload = client.post(
            "/pdfs",
            files={"file": ("Enero2026.PDF.pdf", sample_pdf_bytes, "application/pdf")},
            headers={"Authorization": "Bearer xxx"},
        )
        pdf_id = upload.json()["id"]

        get_resp = client.get(f"/pdfs/{pdf_id}", headers={"Authorization": "Bearer xxx"})

    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == pdf_id


def test_get_pdf_not_found_404(app_with_mocks) -> None:
    app, _, mock_blob, _ = app_with_mocks
    _attach_blob_state(app, mock_blob)

    with TestClient(app) as client:
        response = client.get(
            f"/pdfs/{uuid.uuid4()}",
            headers={"Authorization": "Bearer xxx"},
        )

    assert response.status_code == 404


def test_delete_pdf_soft_deletes(app_with_mocks, sample_pdf_bytes) -> None:
    app, _, mock_blob, _ = app_with_mocks
    _attach_blob_state(app, mock_blob)

    with TestClient(app) as client:
        upload = client.post(
            "/pdfs",
            files={"file": ("Enero2026.PDF.pdf", sample_pdf_bytes, "application/pdf")},
            headers={"Authorization": "Bearer xxx"},
        )
        pdf_id = upload.json()["id"]

        delete_resp = client.delete(
            f"/pdfs/{pdf_id}", headers={"Authorization": "Bearer xxx"}
        )
        list_resp = client.get("/pdfs", headers={"Authorization": "Bearer xxx"})

    assert delete_resp.status_code == 204
    # El PDF eliminado no debe aparecer en list
    ids_in_list = [item["id"] for item in list_resp.json()["items"]]
    assert pdf_id not in ids_in_list


def test_reupload_after_delete_reactivates(app_with_mocks, sample_pdf_bytes) -> None:
    app, _, mock_blob, _ = app_with_mocks
    _attach_blob_state(app, mock_blob)

    with TestClient(app) as client:
        first = client.post(
            "/pdfs",
            files={"file": ("Enero2026.PDF.pdf", sample_pdf_bytes, "application/pdf")},
            headers={"Authorization": "Bearer xxx"},
        )
        pdf_id_first = first.json()["id"]

        client.delete(f"/pdfs/{pdf_id_first}", headers={"Authorization": "Bearer xxx"})

        second = client.post(
            "/pdfs",
            files={"file": ("Enero2026.PDF.pdf", sample_pdf_bytes, "application/pdf")},
            headers={"Authorization": "Bearer xxx"},
        )

    assert second.status_code == 200
    assert second.json()["id"] == pdf_id_first, "re-upload debe reactivar misma fila"
    assert second.json()["status"] == "uploaded"


def test_download_url_returns_sas_url(app_with_mocks, sample_pdf_bytes) -> None:
    app, _, mock_blob, _ = app_with_mocks
    _attach_blob_state(app, mock_blob)

    with TestClient(app) as client:
        upload = client.post(
            "/pdfs",
            files={"file": ("Enero2026.PDF.pdf", sample_pdf_bytes, "application/pdf")},
            headers={"Authorization": "Bearer xxx"},
        )
        pdf_id = upload.json()["id"]

        dl = client.get(
            f"/pdfs/{pdf_id}/download",
            headers={"Authorization": "Bearer xxx"},
        )

    assert dl.status_code == 200
    body = dl.json()
    assert body["url"].startswith("http")
    assert "?" in body["url"]  # tiene query string SAS
    assert "sig=" in body["url"]
    assert body["ttl_seconds"] == 300
