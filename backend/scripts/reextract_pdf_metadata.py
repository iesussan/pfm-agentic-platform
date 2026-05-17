"""Backfill metadata para PDFs existentes — D13 fix.

Re-ejecuta `try_extract_metadata` sobre todos los PDFs no-eliminados en DB y
actualiza `period_start`, `period_end`, `card_last4` si el algoritmo nuevo
extrae valores. Idempotente: correrlo varias veces no rompe nada.

Uso:
    cd backend
    MILUCA_CONFIG_PATH=/path/to/local.toml uv run python scripts/reextract_pdf_metadata.py

Producción: ejecutar después de aplicar cualquier cambio al algoritmo de
extracción que requiera re-procesar archivos ya en Blob (e.g. fix D13).

Ver:
- spec.md §3.7 (algoritmo)
- plan.md §2.6.6 A (bug original con regex genérico "Del...Al")
- ADR si se promueve a feature 5 con LLM-assisted re-extraction.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# Permite correr el script desde la raíz del repo o desde backend/
_BACKEND_SRC = Path(__file__).resolve().parents[1] / "src"
if _BACKEND_SRC.exists() and str(_BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(_BACKEND_SRC))

import psycopg
from azure.storage.blob.aio import BlobServiceClient

from app.pdfs.metadata_extractor import try_extract_metadata
from framework.config import get_settings


async def main() -> None:
    cfg = get_settings()
    if not cfg.blob.connection_string:
        print("ERROR: cfg.blob.connection_string vacío. Configurá local.toml.", file=sys.stderr)
        sys.exit(1)

    blob_svc = BlobServiceClient.from_connection_string(cfg.blob.connection_string)
    updated = 0
    skipped = 0

    try:
        with psycopg.connect(cfg.storage.postgres_dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, user_id, blob_path FROM pdfs WHERE deleted_at IS NULL")
                rows = cur.fetchall()

            print(f"Encontrados {len(rows)} PDFs no-eliminados")

            for pdf_id, user_id, blob_path in rows:
                print(f"\nPDF {pdf_id} blob={blob_path}")
                try:
                    container = blob_svc.get_container_client(cfg.blob.container_pdfs)
                    blob = container.get_blob_client(blob_path)
                    stream = await blob.download_blob()
                    content = await stream.readall()
                except Exception as err:  # noqa: BLE001
                    print(f"  ! download failed: {err}")
                    skipped += 1
                    continue

                meta = try_extract_metadata(content)
                if not meta:
                    print("  - sin match (deja NULL)")
                    skipped += 1
                    continue

                print(f"  + extracted {meta}")
                with conn.cursor() as cur:
                    cur.execute(f"SET LOCAL app.current_user_id = '{user_id}'")
                    cur.execute(
                        "UPDATE pdfs SET period_start=%s, period_end=%s, "
                        "card_last4=%s, payment_due_date=%s WHERE id=%s",
                        (
                            meta.get("period_start"),
                            meta.get("period_end"),
                            meta.get("card_last4"),
                            meta.get("payment_due_date"),
                            pdf_id,
                        ),
                    )
                    conn.commit()
                    updated += 1
    finally:
        await blob_svc.close()

    print(f"\nDone. updated={updated} skipped={skipped}")


if __name__ == "__main__":
    asyncio.run(main())
