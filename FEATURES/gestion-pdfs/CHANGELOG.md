# Changelog — `gestion-pdfs`

Sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y [Semantic Versioning](https://semver.org/lang/es/).

## [Unreleased]

## [0.1.0] — 2026-05-10

> Subida/listado/descarga/eliminado de PDFs de estados de cuenta BCP Visa. Storage en Azure Blob privado con dedup SHA-256, RLS por user_id. Frontend Angular hub con `/app/pdfs`.

### Pre-requisitos

- `framework-base@>=0.1.1` (BlobProvider, dependencies).
- `auth-oauth@>=0.1.1` (CurrentUser, GUC `app.current_user_id` por ADR-001).
- `docs/adrs/ADR-001-rls-guc-namespace.md` aplicado.

### Decisions cerradas

| ID | Decisión | Justificación |
|---|---|---|
| D1 | Frontend layout `/app` = hub + sub-rutas (children) | Escala sin refactor cuando lleguen features adicionales |
| D2 | SAS branch por `auth_mode` en feature-service v0.1.0 | YAGNI; promover a framework cuando 2do consumer lo pida (v0.2.0) |
| D3 | `pdf-uploaded` event emit-only v0.1.0 | Hook listo para feature 5, costo cero ahora |
| D4 | `[features]` TOML section: **REMOVE** | YAGNI; no hay gating activo |
| D5 | `ApplicationEventRegistry` mínimo (~30 LOC frontend) | Patrón ya documentado, costo cero |
| D6 | Soft-delete con re-activación al re-upload | UX: recupera "borrado por error" sin perder datos |
| D7 | SHA-256 streaming + buffer 10MB en memoria | OK para PDFs BCP típicos; refactor a tempfile cuando soportemos >10MB |
| D8 | `(user_id, sha256)` UNIQUE per-user | Mismo PDF en dos cuentas → 2 filas |
| D9 | Naming: `app/pdfs/routes.py` (plural, consistente con `app/auth/routes.py`) | Convención del stack |
| D10 | psycopg sync + dataclass + repo (NO SQLAlchemy ORM) | Consistente con `users_repo.py` |
| D11 | Logout local-only (heredado de `auth-oauth` D11) | Sin server-side revoke en v0.1.0 |
| D14 | Frontend formatea fechas YYYY-MM-DD splitteando string, NO `new Date()` | `new Date("YYYY-MM-DD")` parsea como UTC y `toLocaleDateString('es-PE')` aplica TZ local (UTC-5), causando shift -1 día. Splittear evita el bug. Ver `plan §2.6.6 B` + `spec §3.7` |
| D15 | Etiqueta del statement en UI = mes de cierre del ciclo (`period_end.month`), NO de apertura | BCP nombra el statement por el mes de cierre. Coincide con `original_name` del archivo. Ver `plan §2.6.7 A` + `spec §3.7` |
| D16 | Extraer `payment_due_date` del PDF como dato accionable PFM (nueva columna DB) | Es la fecha más crítica para el usuario ("¿cuándo tengo que pagar?"). Extraer en v0.1.0 evita re-procesar PDFs en feature análisis. Migration 007. Ver `plan §2.6.7 B` + `spec §3.7` |
| D17 | Logos de bancos como assets locales en `/frontend/public/banks/<bank-code>-logo.svg` | Evita dependencia frágil de URLs externas. Convención escalable a más bancos. Ver `plan §2.6.7 C` + `spec §3.8 / §3.8.3` |
| D18 | Rango del ciclo desambiguado por año cuando cruza año | Helper `formatPeriodRangeShortEs` muestra años explícitos cuando `start.year != end.year` ("26 dic 2025 - 25 ene 2026"); los omite cuando son iguales. Ver `plan §2.6.8` |
| D19 | Helpers de fecha validan `0 ≤ monthIdx ≤ 11` antes de indexar `MONTHS_ES`/`MONTHS_ES_SHORT` | Bug latente atrapado por TDD honesta al introducir specs Karma con golden inputs inválidos. `Number.isNaN` no protege contra índices fuera de rango (mes 13 → idx 12 → `undefined`). Refuerza ADR-002. Ver `plan §2.6.9` |
| D13 | Extracción de período anclada al patrón de tarjeta enmascarada (NO regex genérico "Del...Al") | El PDF BCP contiene cláusula "PERIODO Del 01/10/YYYY al 30/09/YYYY" del fee de membresía anual que produce falso positivo. Anclar al pattern `NNNN-NNXX-XXXX-NNNN DD/MM/YY DD/MM/YY` resuelve. Ver `plan §2.6.6 A` + `spec §3.7` |

### Implementation status

| Capa | Status |
|---|---|
| Capa 1 (tabla + repository) | ⏸ PENDING |
| Capa 2 (service + routes + tests) | ⏸ PENDING |
| Capa 3 (frontend service + types) | ⏸ PENDING |
| Capa 4 (frontend hub + components) | ⏸ PENDING |
| Capa 5 (E2E + cierre) | ⏸ PENDING |

### Out of scope (Fase 2 o más)

- Procesamiento/análisis del PDF (feature `analisis-pdf-bcp-visa`).
- Multi-banco (Interbank, BBVA, Diners).
- Vista detalle PDF `/app/pdfs/:id`.
- Thumbnail primera página.
- OCR de PDFs escaneados.
- Streaming upload chunked (resumable).
- Versioning explícito de PDFs.
- Right-to-be-forgotten cascade desde `DELETE /users/{id}`.

### Notas operativas (post-implementación)

#### 2.6.1 Angular `viewChild` signal vs template ref local — shadowing en strict templates

Síntoma observado durante build:
```
TS2349: This expression is not callable.
  Type 'HTMLInputElement' has no call signatures.

    (click)="fileInput()?.nativeElement.click()"
```

Causa raíz: en el template había `<input #fileInput ... />` (template reference variable) Y el componente declaraba `protected readonly fileInput = viewChild<...>('fileInput')` (signal property). En strict template type-check, el resolver Angular ve `fileInput` como el `HTMLInputElement` del template ref (no como el signal), entonces `fileInput()` lo interpreta como llamada al elemento HTML → no callable.

Fix verificado:
- Renombrar el signal a `fileInputRef`.
- Extraer la lógica a un método del componente (`triggerFileInput()`) para evitar acceso a `?.nativeElement.click()` desde el template, lo que también arregla el warning de "Object is possibly undefined".

#### 2.6.2 Fixture path tests integration — backend/ vs root

Síntoma observado:
```
SKIPPED - sample PDF no encontrado: backend/examples/visa/Enero2026.PDF.pdf
```

Causa raíz: el fixture `_SAMPLE_PDF` usó `parents[2]` que apunta a `backend/`, pero `examples/visa/` está en root del repo (no en backend/).

Fix verificado: `parents[3]` para subir un nivel adicional al root. Documentado en el test mismo.

#### 2.6.3 Mocks azure-storage-blob.aio — sync vs async per method

Síntoma observado:
```
AttributeError: 'coroutine' object has no attribute 'get_blob_client'
```

Causa raíz: en el test, mockeé `BlobServiceClient` completo como `AsyncMock`. Pero los métodos `get_container_client` y `get_blob_client` son **sync** (retornan instancias del cliente); solo el método `upload_blob` (en el `BlobClient` final) es async.

Fix verificado: usar `MagicMock` para los wrappers + `AsyncMock` solo para `upload_blob`:

```python
mock_blob_instance = MagicMock()
mock_blob_instance.upload_blob = AsyncMock(return_value=None)

mock_container = MagicMock()
mock_container.get_blob_client = MagicMock(return_value=mock_blob_instance)

mock_blob = MagicMock()
mock_blob.get_container_client = MagicMock(return_value=mock_container)
```

Patrón guardado para futuros tests que mocken `azure-storage-blob.aio`.

#### 2.6.4 FastAPI HTTPStatus deprecation warning — `HTTP_413_REQUEST_ENTITY_TOO_LARGE`

Warning observado durante tests:
```
DeprecationWarning: 'HTTP_413_REQUEST_ENTITY_TOO_LARGE' is deprecated.
Use 'HTTP_413_CONTENT_TOO_LARGE' instead.
```

Causa: en HTTP/1.1 RFC 9110 (2022) se renombró el código 413. Starlette/FastAPI siguió actualizando los nombres pero mantiene back-compat con DeprecationWarning.

Fix: usar `status.HTTP_413_CONTENT_TOO_LARGE` en `service.py`. Diferido a próximo PATCH (impacto cero en runtime).

#### 2.6.5 Frontend — bug crítico zoneless + Zone.js + MSAL providers + RouterLinks + dashboard estático

Hallazgos descubiertos en el primer E2E post-deploy local. Múltiples bugs encadenados que se manifestaron al probar el browser por primera vez con `localhost:4200`. Documentados en `plan.md §2.6.5 (A-F)`. Resumen:

| Sub | Síntoma | Fix verificado |
|---|---|---|
| A | `NG0914 zoneless + Zone.js` cargado pero ignorado, +625 kB bundle | `"polyfills": []` en `angular.json` build/test. Bundle 763 kB → 139 kB (5.5x ↓) |
| B | `NG0201 MsalBroadcastService no provider` en `handleRedirectObservable` | Agregar `MsalBroadcastService` a providers en `app.config.ts` |
| C | Avatar Google `lh3.googleusercontent.com` aparece roto (403 anti-hotlinking) | `referrerpolicy="no-referrer"` en `<img>` + handler `(error)` que oculta el broken image. **No** agregar `crossorigin` |
| D | CTA "Ir a mis PDFs" en `<dashboard-page>` no navega (URL no cambia) | `routerLink="/pdfs"` → `routerLink="/app/pdfs"` (absolute al hub) |
| E | Tras agregar `Routes.children`, `<router-outlet>` queda vacío. HMR no actualiza | Full restart `ng serve` + `rm -rf .angular dist`. Documentar: cambios en `Routes` requieren restart |
| F | Dashboard sigue mostrando "Sube tu primer PDF" tras subir un PDF | **D12 — dual-state**: `<dashboard-page>` inyecta `PdfsService`, consulta count, renderiza Estado A (empty) o Estado B (resumen). Spec actualizada `§3.8.1` |

#### 2.6.6 Extracción de período + timezone shift (D13 + D14)

Hallazgo descubierto en E2E real con `examples/visa/Enero2026.PDF.pdf` (10-may-2026). Frontend mostraba "**setiembre de 2025**" en vez de "**Diciembre 2025**" (período correcto: 26-dic-2025 al 25-ene-2026). Detalles completos en `plan.md §2.6.6 A-B`.

| Sub | Síntoma | Fix verificado |
|---|---|---|
| A | Backend regex genérico `Del\s+...\s+Al\s+...` matchea cláusula de **membresía anual** "PERIODO Del 01/10/2025 al 30/09/2026" antes que el ciclo de facturación | **D13**: regex anclado al patrón único `NNNN-NNXX-XXXX-NNNN DD/MM/YY DD/MM/YY` (verificado en cada página del PDF debajo del header "Ciclo de Facturación"). NO usar fallback genérico. Tests unit asertan valores exactos del fixture (`period_start=2025-12-26`, `period_end=2026-01-25`, `card_last4="7703"`) |
| B | Frontend `new Date("YYYY-MM-DD")` + `toLocaleDateString('es-PE')` shifta -1 día por TZ local (UTC-5 Lima → UTC midnight cae en día anterior) | **D14**: helper compartido `formatPeriodEs()` en `services/util/date-format.ts` que splittea la cadena y mapea el mes vía array `MONTHS_ES`. Aplicado en `<dashboard-page>` y `<pdfs-list>` |

**Backfill**: el PDF subido durante testing local quedó en DB con período de membresía. Se aplicó `backend/scripts/reextract_pdf_metadata.py` (one-shot idempotente) que descarga del Blob, re-extrae con D13 y actualiza DB. Para producción, el script se puede ejecutar como migration manual cuando se re-procesen archivos.

#### 2.6.7 Etiqueta del statement + fecha límite de pago + logo banco (D15 + D16 + D17)

Hallazgo descubierto al validar visualmente que la UI mostraba *"Diciembre 2025"* mientras el archivo se llama `Enero2026.PDF.pdf` y BCP nombra el statement por mes de cierre. Detalles completos en `plan.md §2.6.7 A-C`.

| Sub | Síntoma | Fix verificado |
|---|---|---|
| A | UI mostraba "Diciembre 2025" (period_start.month) cuando BCP llama al statement "Enero 2026" (period_end.month). Spec era ambigua sobre qué mes representa la etiqueta | **D15**: definir explícitamente etiqueta = `formatPeriodEs(period_end)`. Helper común + componentes consumen `period_end`. Criterio 21 spec asierta UI muestra "Enero 2026" |
| B | `payment_due_date` (23/02/26) está en el PDF pero no se extraía. Es el dato más accionable del statement PFM | **D16**: regex `_NEXT_DATE_RE` aplicado al texto remanente tras match del ciclo. Migration `007_pdfs_payment_due_date.py`. Schemas `PdfSummary`/`PdfDetail` extendidos. Test asierta `date(2026, 2, 23)`. Render en card "Pagas hasta: 23 feb 2026" |
| C | Logo BCP referenciado por URL externa de wikimedia | **D17**: SVG bajado a `frontend/public/banks/bcp-logo.svg`. Cards referencian la ruta local. Convención `<bank-code>-logo.svg` para escalar a más bancos |

**Backfill**: re-ejecutar `backend/scripts/reextract_pdf_metadata.py` tras migration 007 para poblar `payment_due_date` en PDFs existentes.

### Snapshot

(Pendiente: copiar a `versions/v0.1.0/` al cerrar el feature.)

### References

- `spec.md §3-§4`.
- `plan.md §3` (capas y orden).
- `tasks.md` (lista accionable).
- `docs/adrs/ADR-001-rls-guc-namespace.md`.
- `framework-base@v0.1.1`, `auth-oauth@v0.1.1`.

[Unreleased]: ../../compare/gestion-pdfs/v0.1.0...HEAD
[0.1.0]: ../../tree/gestion-pdfs/v0.1.0
