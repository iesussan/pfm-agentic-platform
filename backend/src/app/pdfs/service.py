"""service — orquesta upload/list/download/delete de PDFs.

Sync por construcción (psycopg + pypdf son sync). El caller async envuelve
en `asyncio.to_thread` o usa el operations async helpers expuestos.

Decision D2: el SAS se genera con branch por `auth_mode`:
- `connection_string` (local Azurite) → Account-Key SAS.
- `managed_identity` (prod Azure) → User Delegation SAS.

Spec §3.4 + plan §2.4.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from azure.storage.blob import BlobSasPermissions, ContentSettings, generate_blob_sas
from azure.storage.blob.aio import BlobServiceClient
from fastapi import HTTPException, UploadFile, status

from app.pdfs.metadata_extractor import try_extract_metadata
from app.pdfs.repository import PdfRow, PdfsRepo
from app.pdfs.schemas import PdfDetail, PdfDownloadUrl, PdfList, PdfSummary
from framework.config import Settings


logger = logging.getLogger(__name__)


_MAX_BYTES = 10 * 1024 * 1024  # 10MB
_CHUNK = 64 * 1024
_PDF_MAGIC = b"%PDF-"


class PdfsService:
    """Servicio de gestion-pdfs. Inyectado a las routes con `Depends`."""

    def __init__(self, *, settings: Settings, repo: PdfsRepo) -> None:
        self._settings = settings
        self._repo = repo

    # ------------------------------------------------------------------
    # Upload
    # ------------------------------------------------------------------
    async def upload_pdf(
        self,
        *,
        user_id: str,
        file: UploadFile,
        blob_client: BlobServiceClient,
    ) -> PdfDetail:
        """Upload completo: hash → validate → dedup → blob → DB → return."""
        if not file.filename:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="archivo sin nombre",
            )

        content_type = (file.content_type or "").lower()
        if content_type != "application/pdf":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Content-Type inválido: {content_type!r}. Solo PDF.",
            )

        # 1. Hash + size check streaming
        sha, size, content = await self._read_and_hash(file)

        # 2. Magic bytes
        if not content.startswith(_PDF_MAGIC):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="archivo no es un PDF válido (magic bytes ausentes)",
            )

        # 3. Dedup check
        existing = self._repo.find_by_user_sha(user_id, sha)
        if existing is not None:
            if existing.status == "deleted":
                # Reactivar — el blob ya existe, no re-uploadear
                reactivated = self._repo.reactivate(existing.id, user_id)
                if reactivated is None:
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="failed to reactivate pdf",
                    )
                return self._row_to_detail(reactivated)
            # Idempotencia: retornar fila existente
            return self._row_to_detail(existing)

        # 4. Metadata extraction (best-effort)
        metadata = try_extract_metadata(content)

        # 5. Upload a Blob
        blob_path = f"{user_id}/{sha}.pdf"
        await self._upload_blob(blob_client, blob_path, content, file.filename)

        # 6. Insert DB
        row = self._repo.insert(
            user_id=user_id,
            bank="BCP",
            card_type="Visa",
            card_last4=metadata.get("card_last4"),
            period_start=metadata.get("period_start"),
            period_end=metadata.get("period_end"),
            payment_due_date=metadata.get("payment_due_date"),
            blob_path=blob_path,
            sha256=sha,
            size_bytes=size,
            original_name=file.filename,
        )
        return self._row_to_detail(row)

    async def _read_and_hash(self, file: UploadFile) -> tuple[str, int, bytes]:
        """Lee `file` en chunks, hashea SHA-256, retorna (hex, size, content).

        Tope 10MB hard cap → 413.
        """
        sha = hashlib.sha256()
        size = 0
        chunks: list[bytes] = []
        while True:
            chunk = await file.read(_CHUNK)
            if not chunk:
                break
            size += len(chunk)
            if size > _MAX_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=f"archivo excede {_MAX_BYTES // (1024 * 1024)}MB",
                )
            sha.update(chunk)
            chunks.append(chunk)
        return sha.hexdigest(), size, b"".join(chunks)

    async def _upload_blob(
        self,
        blob_client: BlobServiceClient,
        blob_path: str,
        content: bytes,
        filename: str,
    ) -> None:
        container = blob_client.get_container_client(self._settings.blob.container_pdfs)
        blob = container.get_blob_client(blob_path)
        try:
            await blob.upload_blob(
                content,
                overwrite=False,
                content_settings=ContentSettings(
                    content_type="application/pdf",
                    content_disposition=f'inline; filename="{filename}"',
                ),
            )
        except Exception as exc:  # noqa: BLE001
            # ResourceExistsError → blob ya existe (race rara, dedup en DB lo cubre).
            # En ese caso el blob ya tiene el mismo contenido (SHA path), seguir.
            from azure.core.exceptions import ResourceExistsError
            if isinstance(exc, ResourceExistsError):
                logger.info(
                    "blob already exists (probably race) — continuing",
                    extra={"blob_path": blob_path},
                )
                return
            logger.error("blob upload failed", extra={"blob_path": blob_path}, exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="error storing pdf in blob",
            )

    # ------------------------------------------------------------------
    # List
    # ------------------------------------------------------------------
    def list_pdfs(self, user_id: str, limit: int, offset: int) -> PdfList:
        items = self._repo.find_all_by_user(user_id, limit=limit, offset=offset)
        total = self._repo.count_by_user(user_id)
        return PdfList(
            items=[self._row_to_summary(r) for r in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    # ------------------------------------------------------------------
    # Get + Download URL
    # ------------------------------------------------------------------
    def get_pdf(self, user_id: str, pdf_id: str) -> PdfDetail:
        row = self._repo.find_by_id(pdf_id, user_id)
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="pdf not found")
        return self._row_to_detail(row)

    def generate_download_url(
        self, user_id: str, pdf_id: str, blob_client: BlobServiceClient, ttl_minutes: int = 5
    ) -> PdfDownloadUrl:
        row = self._repo.find_by_id(pdf_id, user_id)
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="pdf not found")

        url, expires_at = self._generate_sas_url(
            blob_client=blob_client,
            blob_path=row.blob_path,
            ttl_minutes=ttl_minutes,
        )
        return PdfDownloadUrl(
            url=url,
            expires_at=expires_at,
            ttl_seconds=ttl_minutes * 60,
        )

    def _generate_sas_url(
        self,
        *,
        blob_client: BlobServiceClient,
        blob_path: str,
        ttl_minutes: int,
    ) -> tuple[str, datetime]:
        """Genera URL SAS firmada según `auth_mode` (D2).

        Local (`connection_string`): Account-Key SAS desde `AccountKey` del conn str.
        Prod  (`managed_identity`):  User Delegation SAS desde UDK obtenido via MI.
        """
        expiry = datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)
        container = self._settings.blob.container_pdfs

        if self._settings.blob.auth_mode == "connection_string":
            # Extraer AccountName + AccountKey del connection_string
            conn = self._settings.blob.connection_string or ""
            parts: dict[str, str] = {}
            for kv in conn.split(";"):
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    parts[k] = v
            account_name = parts.get("AccountName", "devstoreaccount1")
            account_key = parts.get("AccountKey", "")
            blob_endpoint = parts.get(
                "BlobEndpoint",
                f"http://127.0.0.1:10000/{account_name}",
            )

            sas = generate_blob_sas(
                account_name=account_name,
                container_name=container,
                blob_name=blob_path,
                account_key=account_key,
                permission=BlobSasPermissions(read=True),
                expiry=expiry,
            )
            url = f"{blob_endpoint.rstrip('/')}/{container}/{blob_path}?{sas}"
            return url, expiry

        # managed_identity (prod)
        udk = blob_client.get_user_delegation_key(  # type: ignore[attr-defined]
            key_start_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            key_expiry_time=expiry + timedelta(minutes=1),
        )
        sas = generate_blob_sas(
            account_name=blob_client.account_name,  # type: ignore[attr-defined]
            container_name=container,
            blob_name=blob_path,
            user_delegation_key=udk,
            permission=BlobSasPermissions(read=True),
            expiry=expiry,
        )
        url = f"{blob_client.url.rstrip('/')}{container}/{blob_path}?{sas}"  # type: ignore[attr-defined]
        return url, expiry

    # ------------------------------------------------------------------
    # Delete (soft)
    # ------------------------------------------------------------------
    def delete_pdf(self, user_id: str, pdf_id: str) -> None:
        deleted = self._repo.soft_delete(pdf_id, user_id)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="pdf not found")

    # ------------------------------------------------------------------
    # Helpers de mapeo
    # ------------------------------------------------------------------
    @staticmethod
    def _row_to_summary(row: PdfRow) -> PdfSummary:
        return PdfSummary(
            id=row.id,
            bank=row.bank,
            card_type=row.card_type,
            card_last4=row.card_last4,
            period_start=row.period_start,
            period_end=row.period_end,
            payment_due_date=row.payment_due_date,
            status=row.status,  # type: ignore[arg-type]
            uploaded_at=row.uploaded_at,
            original_name=row.original_name,
        )

    @staticmethod
    def _row_to_detail(row: PdfRow) -> PdfDetail:
        return PdfDetail(
            id=row.id,
            bank=row.bank,
            card_type=row.card_type,
            card_last4=row.card_last4,
            period_start=row.period_start,
            period_end=row.period_end,
            payment_due_date=row.payment_due_date,
            status=row.status,  # type: ignore[arg-type]
            uploaded_at=row.uploaded_at,
            original_name=row.original_name,
            sha256=row.sha256,
            size_bytes=row.size_bytes,
            blob_path=row.blob_path,
            analyzed_at=row.analyzed_at,
            deleted_at=row.deleted_at,
        )
