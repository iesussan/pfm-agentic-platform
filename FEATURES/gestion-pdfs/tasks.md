---
feature: gestion-pdfs
artifact: tasks
version: 0.1.0
status: implemented
depends_on:
  - spec@0.1.0
  - plan@0.1.0
---

# Tasks — `gestion-pdfs@0.1.0`

> Status: `[ ]` pending, `[~]` in progress, `[x]` done.

## Bootstrap (cleanups del audit pre-implementación)

- [ ] **B0** — Cleanup D4: drop `[features]` section de `config/sample.toml` + `config/local.toml` + field `FeaturesCfg` en `framework/config.py`.

## Capa 1 — Backend tabla + repository

- [ ] **C1.1** — `backend/alembic/versions/006_pdfs_table.py` con tabla `pdfs` + FK a users + indices + UNIQUE `(user_id, sha256)` + RLS policy `pdfs_owner` con GUC **`app.current_user_id`** (ADR-001).
- [ ] **C1.2** — `backend/src/app/pdfs/__init__.py` con re-export del `router`.
- [ ] **C1.3** — `backend/src/app/pdfs/repository.py`:
  - `PdfRow` dataclass.
  - `PdfsRepo` (psycopg sync, idéntico patrón a `UsersRepo`):
    - `_set_rls_user(cur, user_id)` helper (SET LOCAL `app.current_user_id`).
    - `find_all_by_user(user_id, limit, offset) -> list[PdfRow]`.
    - `find_by_id(pdf_id, user_id) -> Optional[PdfRow]`.
    - `find_by_user_sha(user_id, sha256) -> Optional[PdfRow]`.
    - `insert(...) -> PdfRow` (con `ON CONFLICT (user_id, sha256) DO NOTHING + RETURNING` para race-safety).
    - `reactivate(pdf_id, user_id) -> PdfRow` (status='uploaded', deleted_at=NULL, uploaded_at=now).
    - `soft_delete(pdf_id, user_id) -> bool`.

## Capa 2 — Backend service + routes + tests

- [ ] **C2.1** — `backend/src/app/pdfs/schemas.py` con Pydantic:
  - `PdfSummary` (id, period_start, period_end, card_last4, status, uploaded_at).
  - `PdfDetail` extends Summary (sha256, size_bytes, bank, card_type, original_name, deleted_at).
  - `PdfList` (items, total, limit, offset).
  - `PdfDownloadUrl` (url, expires_at).
- [ ] **C2.2** — `backend/src/app/pdfs/metadata_extractor.py` con `try_extract_metadata(content) -> dict`:
  - Regex period BCP.
  - Regex card_last4.
  - Failure-safe (retorna `{}` en cualquier error).
- [ ] **C2.3** — `backend/src/app/pdfs/service.py` con:
  - `_read_and_hash(file) -> (sha, size, content)` con tope 10MB → 413.
  - `_validate_pdf(content)` magic bytes `%PDF-` → 400 si missing.
  - `_generate_sas_url(blob_client, blob_path, settings, ttl_min=5)` con branch `auth_mode` (D2).
  - `upload_pdf(user, file, blob_client) -> PdfDetail`.
  - `list_pdfs(user, limit, offset) -> PdfList`.
  - `get_pdf(user, pdf_id) -> PdfDetail`.
  - `generate_download_url(user, pdf_id, blob_client, ttl_min=5) -> PdfDownloadUrl`.
  - `delete_pdf(user, pdf_id) -> None`.
- [ ] **C2.4** — `backend/src/app/pdfs/routes.py` con APIRouter prefix `/pdfs`:
  - `POST /pdfs` (multipart con `file`).
  - `GET /pdfs?limit=N&offset=M`.
  - `GET /pdfs/{id}`.
  - `GET /pdfs/{id}/download`.
  - `DELETE /pdfs/{id}`.
  - Todos con `CurrentUserDep` + acceso a `blob_client` via `request.app.state`.
- [ ] **C2.5** — Wire `app.include_router(pdfs.router)` en `framework/api/server.py`.
- [ ] **C2.6** — Tests unit `tests/unit/pdfs/test_metadata_extractor.py`:
  - Caso real: extrae correctamente de `examples/visa/Enero2026.PDF.pdf`.
  - Caso fallback: PDF sin texto retorna `{}`.
  - Caso corrupto: bytes inválidos retorna `{}`.
- [ ] **C2.7** — Tests integration `tests/integration/test_pdfs_routes.py`:
  - Upload válido → 200 + blob mock called once.
  - Upload non-PDF → 400.
  - Upload >10MB → 413.
  - Upload no magic bytes → 400.
  - Upload mismo SHA twice → 200 retorna mismo id, blob mock NOT called second time.
  - Upload after delete → re-activates.
  - List + get + download URL + delete happy paths.

## Capa 3 — Frontend service + types

- [ ] **C3.1** — `frontend/src/app/services/application-event-registry.service.ts` (D5): pub/sub mínimo con `Subject<ApplicationEvent>` + `emit`/`on` typed.
- [ ] **C3.2** — `frontend/src/app/services/model/pdf.model.ts`:
  - `PdfStatus` literal type.
  - `PdfSummary`, `PdfDetail`, `PdfList`, `PdfDownloadUrl` interfaces.
  - `ApplicationEvent` discriminated union starting con `'pdf-uploaded'`.
- [ ] **C3.3** — `frontend/src/app/services/pdfs.service.ts`:
  - `upload(file) -> Observable<HttpEvent<PdfDetail>>` (reportProgress).
  - `list(limit, offset) -> Observable<PdfList>`.
  - `get(id) -> Observable<PdfDetail>`.
  - `downloadUrl(id) -> Observable<PdfDownloadUrl>`.
  - `delete(id) -> Observable<void>`.

## Capa 4 — Frontend hub refactor + components

- [ ] **C4.1** — Refactor `<app-shell>` (D1):
  - Layout con header (logo + nav links + avatar + logout) + `<router-outlet>`.
  - Nav links: "Inicio" → `/app`, "Mis PDFs" → `/app/pdfs`.
  - Responsive: nav horizontal en desktop, sticky bottom o hamburger en mobile (v0.1.0: horizontal scrollable suficiente).
- [x] **C4.2** — `<dashboard-page>` standalone (D12 dual-state, ver spec §3.8.1):
  - Inyecta `PdfsService` + `ApplicationEventRegistry`.
  - `loadPdfs()` en constructor → `pdfs.list(limit=1)` para chequear count.
  - `signal<PdfSummary[]> pdfs` + `signal<boolean> loading` + `computed hasPdfs`.
  - Template condicional `@if (loading()) {skeleton} @else if (hasPdfs()) {resumen} @else {empty}`.
  - **Empty state**: card "Sube tu primer PDF" + CTA `routerLink="/app/pdfs"`.
  - **Resumen state**: card "Tus estados de cuenta" + count + último período (formato "Mes Año" español) + CTA `Ver mis PDFs`.
  - Sub a `applicationEvents.on('pdf-uploaded')` para refresh sin recargar.
  - Greeting "Hola {user.name}" en ambos estados.
- [ ] **C4.3** — `<pdf-upload-zone>` standalone:
  - Drag-and-drop con visual hover state.
  - Fallback `<input type="file" accept="application/pdf">`.
  - Signal `progress`, `uploading`, `error`.
  - Output event `uploaded` (emite también vía `ApplicationEventRegistry`).
- [ ] **C4.4** — `<pdfs-list>` standalone:
  - Cards con period (Mes Año o "Sin metadata"), status badge, card_last4, fecha upload, acciones (download, delete).
  - Empty state (icono FA + texto + CTA).
  - Skeleton loaders al cargar.
- [ ] **C4.5** — `<pdfs-page>` standalone que compone upload-zone + list + maneja eventos.
- [ ] **C4.6** — Update `app.routes.ts` con `path: 'app'` children (D1 hub pattern).

## Capa 5 — Validación + cierre

- [ ] **V1** — Migration 006 aplicada (alembic head → 006).
- [ ] **V2** — `pytest tests/ --cov=app.pdfs --cov-fail-under=80` → pass.
- [ ] **V3** — Backend boot OK con resolver + pdfs router enchufado.
- [ ] **V4** — Frontend `ng build --configuration production` clean.
- [ ] **V5** — E2E manual con cuenta Google real:
  - Login → llega a `/app` (dashboard) ✅.
  - Click "Mis PDFs" → navega a `/app/pdfs` ✅.
  - Drag `examples/visa/Enero2026.PDF.pdf` → progress bar → aparece en lista ✅.
  - Download → URL SAS funciona ✅.
  - Delete → desaparece de lista ✅.
- [ ] **V6** — E2E manual: re-upload mismo PDF → mismo id retornado (dedup) ✅.
- [ ] **V7** — E2E manual: upload non-PDF → error visible ✅.
- [ ] **C1** — Snapshot `versions/v0.1.0/` (copy spec + plan + tasks).
- [ ] **C2** — `CHANGELOG.md` `[0.1.0]` con fecha + 17 criterios verificados.
- [ ] **C3** — Marcar todos task ids `[x]` + update SQL todos.

## Definition of Done

`gestion-pdfs@v0.1.0` cierra cuando:
1. Las 17 criterios aceptación de `spec §6` verificados.
2. Coverage `app/pdfs/` ≥80%.
3. E2E manual con cuenta real + `Enero2026.PDF.pdf` pasa.
4. Snapshot inmutable en `versions/v0.1.0/`.
5. CHANGELOG entry con fecha.
6. SQL todos `gestion-pdfs-{spec,plan,tasks,impl}` → done.
