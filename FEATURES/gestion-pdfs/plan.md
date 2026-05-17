---
feature: gestion-pdfs
artifact: plan
version: 0.1.0
status: implemented
depends_on:
  - spec@0.1.0
  - framework-base@>=0.1.1
  - auth-oauth@>=0.1.1
---

# Plan de implementación — `gestion-pdfs@0.1.0`

## 1. Enfoque

5 capas secuenciales:
1. Backend tabla + repository (psycopg sync + dataclass).
2. Backend service (upload + dedup + SAS) + routes + tests.
3. Frontend service + types.
4. Frontend hub refactor + components (`<app-shell>` → `<router-outlet>`, agregar `<pdfs-page>` + `<dashboard-page>`).
5. E2E manual con cuenta real + `Enero2026.PDF.pdf` + cierre.

## 2. Decisiones técnicas

### 2.1 Backend deps (sin cambios — ya pinneadas en framework-base)

| Lib | Versión | Uso |
|---|---|---|
| `psycopg[binary]>=3.1` | ya en deps | DB access (consistente con `users_repo.py`) |
| `azure-storage-blob>=12.24` | ya en deps | Blob upload + SAS generation |
| `pypdf>=4.0` | ya en deps | Metadata extraction best-effort |
| `python-multipart>=0.0.9` | ya en deps | FastAPI multipart upload |

### 2.2 Streaming SHA-256 + 10MB hard cap

Para evitar OOM con archivos grandes y soportar 10MB tope:

```python
async def _read_and_hash(file: UploadFile) -> tuple[str, int, bytes]:
    """Lee `file` en chunks, hashea, retorna (sha256, size, content).
    
    Levanta HTTPException(413) si excede 10MB.
    """
    sha = hashlib.sha256()
    size = 0
    chunks: list[bytes] = []
    while True:
        chunk = await file.read(64 * 1024)  # 64KB chunks
        if not chunk:
            break
        size += len(chunk)
        if size > 10 * 1024 * 1024:
            raise HTTPException(413, "El archivo excede 10MB")
        sha.update(chunk)
        chunks.append(chunk)
    return sha.hexdigest(), size, b"".join(chunks)
```

Buffer total in-memory (≤10MB) es OK para PDFs BCP típicos. Si crecemos a >10MB, refactor a `tempfile.SpooledTemporaryFile` con `max_size=5MB` (memoria) + spill a disco.

### 2.3 Blob upload con cliente del BlobProvider

`BlobProvider` ya monta `state.blob_client = BlobServiceClient` en lifespan. El service del feature lo obtiene via `Request.app.state.blob_client`.

```python
async def _upload_blob(blob_client: BlobServiceClient, blob_path: str, content: bytes) -> None:
    container = blob_client.get_container_client(settings.blob.container_pdfs)
    blob = container.get_blob_client(blob_path)
    await blob.upload_blob(content, overwrite=False, content_settings=ContentSettings(content_type="application/pdf"))
```

`overwrite=False` defensa: si el blob ya existe (race rara), upload falla con `ResourceExistsError`. Ya cubierto por dedup en DB layer (UniqueViolation también captura race).

### 2.4 SAS branching local vs prod (D2)

```python
def _generate_sas_url(
    blob_client: BlobServiceClient,
    blob_path: str,
    *,
    settings: Settings,
    ttl_minutes: int = 5,
) -> tuple[str, datetime]:
    """Genera URL SAS firmada según `auth_mode`. Retorna (url, expires_at)."""
    expiry = datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)
    container = settings.blob.container_pdfs

    if settings.blob.auth_mode == "connection_string":
        # Local Azurite: extraer account_key del connection_string + Account-Key SAS
        parts = dict(p.split("=", 1) for p in settings.blob.connection_string.split(";") if "=" in p)
        account_key = parts.get("AccountKey", "")
        account_name = parts.get("AccountName", "devstoreaccount1")
        sas = generate_blob_sas(
            account_name=account_name,
            container_name=container,
            blob_name=blob_path,
            account_key=account_key,
            permission=BlobSasPermissions(read=True),
            expiry=expiry,
        )
    else:
        # Prod managed_identity: User Delegation SAS
        udk = blob_client.get_user_delegation_key(
            key_start_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            key_expiry_time=expiry + timedelta(minutes=1),
        )
        sas = generate_blob_sas(
            account_name=blob_client.account_name,
            container_name=container,
            blob_name=blob_path,
            user_delegation_key=udk,
            permission=BlobSasPermissions(read=True),
            expiry=expiry,
        )

    blob_url = f"{blob_client.url.rstrip('/')}/{container}/{blob_path}"
    return f"{blob_url}?{sas}", expiry
```

Nota: en azurite, `account_name=devstoreaccount1` y el connection_string trae la account key conocida del emulador.

### 2.5 Extracción metadata anclada al patrón de tarjeta (D13)

Algoritmo determinístico — ver `spec.md §3.7` para razón y ejemplo. Resumen:

```python
import io
import re
from datetime import date
import pypdf

# Patrón único: número de tarjeta enmascarado seguido por start + end del ciclo.
# El espacio entre los 3 elementos es uno o más whitespace (incluye \t y \xa0).
_BILLING_CYCLE_RE = re.compile(
    r"(?P<card>\d{4}-\d{2}[Xx*]{2}-[Xx*]{4}-(?P<last4>\d{4}))\s+"
    r"(?P<start>\d{2}/\d{2}/\d{2})\s+"
    r"(?P<end>\d{2}/\d{2}/\d{2})"
)

def _parse_date(text: str) -> date | None:
    parts = text.split("/")
    if len(parts) != 3:
        return None
    try:
        d, m, y = int(parts[0]), int(parts[1]), int(parts[2])
        if y < 100:
            y += 2000
        return date(year=y, month=m, day=d)
    except (ValueError, TypeError):
        return None

def try_extract_metadata(content: bytes) -> dict:
    try:
        reader = pypdf.PdfReader(io.BytesIO(content))
        text = "\n".join((p.extract_text() or "") for p in reader.pages[:2])
    except Exception:
        return {}

    m = _BILLING_CYCLE_RE.search(text)
    if not m:
        # NO usar fallback genérico "Del...Al" — produce falso positivo
        # con la cláusula "PERIODO Del 01/10/2025 al 30/09/2026" del fee
        # de membresía anual.
        return {}

    out: dict = {"card_last4": m.group("last4")}
    if (start := _parse_date(m.group("start"))):
        out["period_start"] = start
    if (end := _parse_date(m.group("end"))):
        out["period_end"] = end
    return out
```

Best-effort: failure silente, retorna `{}`. Feature 5 lo intentará de nuevo con más contexto.

**Validación con fixture real**: el test `tests/unit/pdfs/test_metadata_extractor.py` debe asertear contra valores exactos del PDF `examples/visa/Enero2026.PDF.pdf`:

| Campo | Valor esperado |
|---|---|
| `period_start` | `date(2025, 12, 26)` |
| `period_end`   | `date(2026, 1, 25)` |
| `card_last4`   | `"7703"` |

### 2.6 Frontend upload con progress (HttpClient + report)

```typescript
this.http.post<PdfDetail>(`${environment.apiUrl}/pdfs`, formData, {
  reportProgress: true,
  observe: 'events',
}).pipe(
  takeUntilDestroyed(this.destroyRef),
).subscribe({
  next: (event) => {
    if (event.type === HttpEventType.UploadProgress && event.total) {
      this.progress.set(Math.round((100 * event.loaded) / event.total));
    } else if (event.type === HttpEventType.Response && event.body) {
      this.events.emit({ type: 'pdf-uploaded', pdfId: event.body.id });
    }
  },
  error: (err) => this.error.set(err?.error?.detail ?? 'Error al subir'),
});
```

### 2.7 Frontend hub refactor

`app.routes.ts`:

```typescript
{
  path: 'app',
  canActivate: [authGuard],
  loadComponent: () => import('./components/app-shell/app-shell').then(m => m.AppShell),
  children: [
    { path: '', loadComponent: () => import('./components/dashboard-page/dashboard-page').then(m => m.DashboardPage) },
    { path: 'pdfs', loadComponent: () => import('./components/pdfs-page/pdfs-page').then(m => m.PdfsPage) },
  ],
},
```

`<app-shell>` refactor a layout shell con `<router-outlet>` + nav + header (logout, avatar).

### 2.8 Cleanup TOML (D4)

Eliminar sección `[features]` de `config/sample.toml` + `config/local.toml` + field `FeaturesCfg` en `framework/config.py`. **Razón**: ningún código consume `settings.features.*` actualmente; YAGNI. v0.2.0 evaluará si vale la pena cuando haya gating real.

## 3. Capas / orden de ejecución

### Capa 1 — Backend tabla + repository

1. `backend/alembic/versions/006_pdfs_table.py` — tabla pdfs + RLS policy `pdfs_owner` con GUC `app.current_user_id` (ADR-001).
2. `backend/src/app/pdfs/__init__.py`.
3. `backend/src/app/pdfs/repository.py`:
   - `PdfRow` dataclass (similar a `UserRow`).
   - `PdfsRepo` con `find_all_by_user(user_id, limit, offset)`, `find_by_id(pdf_id, user_id)`, `find_by_user_sha(user_id, sha256)`, `insert(...)`, `reactivate(pdf_id)`, `soft_delete(pdf_id, user_id)`.
   - `_set_rls_user(cur, user_id)` helper (idéntico al de `users_repo.py`).
4. Cleanup: drop `[features]` section + `FeaturesCfg` (D4).

### Capa 2 — Backend service + routes + tests

5. `backend/src/app/pdfs/schemas.py` — `PdfDetail`, `PdfSummary`, `PdfList`, `PdfDownloadUrl` Pydantic.
6. `backend/src/app/pdfs/metadata_extractor.py` — `try_extract_metadata(content) -> dict`.
7. `backend/src/app/pdfs/service.py` — `PdfsService` con:
   - `upload_pdf(user, file) -> PdfDetail`.
   - `list_pdfs(user, limit, offset) -> list[PdfSummary]`.
   - `get_pdf(user, pdf_id) -> PdfDetail`.
   - `generate_download_url(user, pdf_id, ttl_min=5) -> PdfDownloadUrl`.
   - `delete_pdf(user, pdf_id) -> None`.
8. `backend/src/app/pdfs/routes.py` — APIRouter `/pdfs` con 5 endpoints (D9: routes.py plural, consistente con `app/auth/`).
9. Wire `app.include_router(pdfs_router)` en `framework/api/server.py`.
10. Tests unit `tests/unit/pdfs/test_metadata_extractor.py` con `examples/visa/Enero2026.PDF.pdf`.
11. Tests integration `tests/integration/test_pdfs_routes.py` (TestClient + mock blob_client + Postgres real).

### Capa 3 — Frontend service + types

12. `frontend/src/app/services/application-event-registry.service.ts` — pub/sub mínimo (D5).
13. `frontend/src/app/services/model/pdf.model.ts` — `PdfDetail`, `PdfSummary`, `PdfStatus`, `PdfDownloadUrl`.
14. `frontend/src/app/services/pdfs.service.ts` — `upload(file)` (con HttpEvent), `list(limit, offset)`, `get(id)`, `downloadUrl(id)`, `delete(id)`.

### Capa 4 — Frontend hub refactor + components

15. Refactor `<app-shell>` → layout con header + nav + `<router-outlet>` + logout.
16. Crear `<dashboard-page>` con CTA a `/app/pdfs`.
17. Crear `<pdf-upload-zone>` standalone (drag-and-drop + progress + error).
18. Crear `<pdfs-list>` standalone (cards mobile-first).
19. Crear `<pdfs-page>` que compone upload-zone + list + maneja eventos.
20. Update `app.routes.ts` con children (D1 hub pattern).

### Capa 5 — E2E + cierre

21. E2E manual: login Google → `/app` → "Mis PDFs" → subir `Enero2026.PDF.pdf` → verificar lista → descargar → eliminar.
22. Tests E2E backend `pytest --cov=app.pdfs --cov-fail-under=80`.
23. Snapshot `versions/v0.1.0/` (copy spec + plan + tasks).
24. CHANGELOG `[0.1.0]` con fecha.
25. Mark `auth-oauth-impl` ya hecho; agregar `gestion-pdfs-impl` done.

## 4. Hallazgos operativos (registro durante implementación)

### 2.6.1 Angular `viewChild` signal vs template ref local — shadowing en strict templates

- **Síntoma**: build TS2349 `Type 'HTMLInputElement' has no call signatures` en template `(click)="fileInput()?.nativeElement.click()"`.
- **Causa raíz**: `<input #fileInput>` (template reference variable) y `viewChild('fileInput')` con el mismo nombre confunden al type-checker estricto; el resolver ve `fileInput` como `HTMLInputElement` (no signal) y `fileInput()` lo invoca como llamada al elemento.
- **Fix verificado**: renombrar el signal a `fileInputRef` + método helper `triggerFileInput()` para extraer la lógica al componente.

### 2.6.2 Fixture path tests integration — `parents[2]` vs `parents[3]`

- **Síntoma**: `tests/integration/test_pdfs_routes.py` salta tests con `SKIPPED - sample PDF no encontrado: backend/examples/visa/Enero2026.PDF.pdf`.
- **Causa raíz**: `Path(__file__).resolve().parents[2]` apunta a `backend/`, pero `examples/visa/` vive en root del repo.
- **Fix verificado**: `parents[3]` para subir al root del repo. Documentado en el test.

### 2.6.3 Mocks `azure-storage-blob.aio` — sync wrappers vs async upload

- **Síntoma**: `AttributeError: 'coroutine' object has no attribute 'get_blob_client'` al ejecutar tests integration.
- **Causa raíz**: tipear `BlobServiceClient` completo como `AsyncMock` rompe los wrappers `get_container_client` y `get_blob_client` que son **síncronos**. Solo `upload_blob` (en `BlobClient` final) es async.
- **Fix verificado**: usar `MagicMock` para los wrappers + `AsyncMock` solo para `upload_blob`. Patrón guardado en el test mismo.

### 2.6.4 FastAPI HTTPStatus deprecation — `HTTP_413_REQUEST_ENTITY_TOO_LARGE`

- **Síntoma**: DeprecationWarning durante test suite — `HTTP_413_REQUEST_ENTITY_TOO_LARGE` deprecado en RFC 9110.
- **Causa raíz**: en HTTP/1.1 (2022) se renombró 413 a "Content Too Large"; Starlette mantiene back-compat con warning.
- **Fix verificado**: usar `status.HTTP_413_CONTENT_TOO_LARGE` en `service.py`.

### 2.6.5 Frontend — bug crítico zoneless + Zone.js + MSAL providers + RouterLinks + dashboard estático

Hallazgos descubiertos en el primer E2E post-deploy local. Múltiples bugs encadenados que se manifestaron al probar el browser por primera vez con `localhost:4200`.

**A) NG0914 zoneless + Zone.js polyfill mezclados**

- **Síntoma consola**: `NG0914: The application is using zoneless change detection, but is still loading Zone.js. Consider removing Zone.js...`
- **Causa raíz**: `angular.json` listaba `"polyfills": ["zone.js"]` (default del scaffolding `ng new`), pero `app.config.ts` usa `provideZonelessChangeDetection()`. Zone.js cargado pero ignorado, agregando ~625 kB innecesarios al bundle.
- **Fix verificado**: `"polyfills": []` en build + test configs de `angular.json`. Bundle inicial bajó de **763 kB → 139 kB** (5.5x menor).

**B) NG0201 `MsalBroadcastService` no provisto**

- **Síntoma consola**: `[AuthMicrosoftService] handleRedirectObservable failed ɵNotFound: NG0201: No provider found for MsalBroadcastService`.
- **Causa raíz**: en MSAL Angular v3+, `MsalService.handleRedirectObservable()` usa internamente `MsalBroadcastService` para emitir eventos (`MSAL_LOGIN_SUCCESS`, etc.). Aunque nuestro código no lo inyecta directamente, MSAL lo necesita. El scaffolding de `app.config.ts` no lo incluyó.
- **Fix verificado**: agregar `MsalBroadcastService` a `providers` en `app.config.ts`. NG0201 desaparece y `handleRedirectObservable` ya no entra al `catch`.

**C) Avatar Google roto en `<app-shell>`**

- **Síntoma**: el `<img>` con URL `https://lh3.googleusercontent.com/...` aparece como imagen quebrada (broken image icon + alt "avatar" visible).
- **Causa raíz**: Google sirve imágenes de perfil desde `lh3.googleusercontent.com` con política de **referrer-policy estricta**. Si el navegador envía el `Referer` header con el dominio del sitio (default), Google devuelve 403. Es una protección anti-hotlinking.
- **Fix verificado**: agregar `referrerpolicy="no-referrer"` al `<img>`. Adicionalmente, handler `(error)="onAvatarError($event)"` oculta el `<img>` si por cualquier razón falla. **Importante**: NO agregar `crossorigin="anonymous"` — google rechaza preflight CORS y la imagen no carga.

**D) `routerLink` absoluto vs relativo a feature en `<dashboard-page>`**

- **Síntoma**: CTA "Ir a mis PDFs" no navega en absoluto (URL no cambia).
- **Causa raíz**: el atributo escrito era `routerLink="/pdfs"` pero la ruta real es `/app/pdfs` (hub pattern D1). El router intentaba navegar a `/pdfs` que está unhandled (cae al wildcard → redirect a `/login`, pero el authGuard pasa y queda en limbo).
- **Fix verificado**: `routerLink="/app/pdfs"` absoluto. Considerar alternativa: `routerLink="pdfs"` relativo + `relativeTo: this.route` — pero absoluto es más explícito para componentes en hub.

**E) HMR no recoge cambios en `Routes.children`**

- **Síntoma**: tras agregar `children: [...]` a la ruta `app` en `app.routes.ts`, el `<router-outlet>` del shell quedaba vacío. Hard refresh no resolvía. `/app` mostraba header + nav pero ningún componente child.
- **Causa raíz**: Angular dev server (`ng serve` con HMR) reconstruye chunks pero el `Router` config se evalúa **una sola vez al boot** (via `provideRouter(routes)`). Cambios estructurales en `Routes` (especialmente children, guards, resolvers) requieren full restart + `rm -rf .angular dist`.
- **Fix verificado**: `pkill -f "ng serve"; rm -rf .angular dist; npx ng serve`. Documentar en CONTRIBUTING o README. Tras restart, child `''` (dashboard) y `'pdfs'` montan correctamente en el outlet.

**F) `<dashboard-page>` no reactivo al estado de PDFs (gap de spec — D12)**

- **Síntoma**: usuario sube 1 PDF en `/app/pdfs`, vuelve a `/app`, sigue viendo "Sube tu primer PDF" como si no tuviera nada. Falso negativo UX.
- **Causa raíz**: la spec v0.1.0 §3.8 definió el dashboard como **estático** ("card 'Sube tu primer PDF' + CTA"). Nunca contempló el caso "usuario con PDFs ya subidos". El componente `<dashboard-page>` no inyectaba `PdfsService` ni consultaba la lista.
- **Decisión post-implementación**: cerrar **D12 — dashboard dual-state** (ver spec §3.8.1).
  - Estado A (sin PDFs): card "Sube tu primer PDF" + CTA `Ir a mis PDFs`.
  - Estado B (con PDFs): card "Tus estados de cuenta" + count + último período + CTA `Ver mis PDFs`.
  - Estado C (loading): skeleton del card.
- **Fix verificado**: `<dashboard-page>` ahora inyecta `PdfsService.list(limit=1)`, `signal<PdfSummary[]>` con la lista, computed para `hasPdfs`. Se suscribe a `ApplicationEventRegistry.on('pdf-uploaded')` para refresh sin recargar. Empty state y populated state son condicionales en template (`@if (loading()) {...} @else if (hasPdfs()) {...} @else {...}`).

### 2.6.7 Etiqueta del statement + extracción de fecha límite de pago (D15 + D16 + D17)

Hallazgo descubierto al validar visualmente que la UI mostraba *"Diciembre 2025"* mientras el archivo se llama `Enero2026.PDF.pdf` y BCP nombra al statement por el mes de cierre.

#### A) Spec ambigua sobre la etiqueta humana del período (D15)

- **Síntoma**: usuario reporta inconsistencia entre vistas, pero ambas mostraban "Diciembre 2025" (eran consistentes). El choque real era con el nombre del archivo y la convención BCP, que llaman al statement "Enero 2026".
- **Causa raíz**: spec §3.7 (versión previa) decía extraer `period_start` y `period_end` y §3.8 decía mostrar "period" en cards, pero **nunca definía qué representa la etiqueta humana**. El código resolvió arbitrariamente con `period_start.month` → "Diciembre 2025".
- **Fix verificado (D15)**: la spec ahora define explícitamente que la etiqueta del statement = `formatPeriodEs(period_end)` (mes de cierre). Helper común actualizado, componentes consumen `period_end`.

#### B) `payment_due_date` no se extraía (D16)

- **Síntoma**: el dato "Fecha límite de pago: 23/02/26" está en el PDF y es el más accionable para el usuario PFM ("¿cuándo tengo que pagar?"), pero no se extraía ni se almacenaba.
- **Causa raíz**: omisión de la spec original (§3.7 listaba solo `period_start`, `period_end`, `card_last4`).
- **Fix verificado (D16)**: agregado al modelo de datos + algoritmo de extracción. Regex `_NEXT_DATE_RE` aplicado al texto remanente después del match del ciclo. Migration `007_pdfs_payment_due_date.py`. Schemas `PdfSummary` y `PdfDetail` extendidos. Test asierta `payment_due_date = date(2026, 2, 23)` para el fixture.

#### C) Logo del banco como dependencia externa (D17)

- **Síntoma**: la spec inicial no contemplaba branding por banco. Cuando se pidió mostrar el logo de BCP, la opción más rápida era referenciar la URL de wikimedia.
- **Causa raíz**: dependencia externa frágil — wikimedia puede mover/renombrar el archivo, romper la UI sin aviso.
- **Fix verificado (D17)**: SVG bajado a `/frontend/public/banks/bcp-logo.svg` (servido como asset estático). Cards de `<pdfs-list>` referencian la ruta local. Convención escalable a más bancos: `<bank-code>-logo.svg`.

**Bump de versión asociado**: D15 = PATCH (cambio de display sin cambio de contrato externo). D16 = MINOR (nuevo campo en schema DB). D17 = PATCH (asset frontend). Como `gestion-pdfs` aún está en `draft v0.1.0`, los tres se acumulan en el draft.

### 2.6.8 Ciclo de facturación con años ambiguos (D18)

- **Síntoma**: card mostraba "Ciclo 26 dic - 25 ene" sin años. Para ciclos BCP que cruzan año (lo más común dado que el corte cae mid-month), el lector no puede deducir si es 2024-25, 2025-26 o 2026-27. El título del card ("Enero 2026") da el año de cierre, pero el lector tiene que hacer inferencia para deducir el año de apertura.
- **Causa raíz**: `formatPeriodRangeShortEs` omitía siempre el año asumiendo que el contenedor lo proveía. Esa asunción es correcta para statements intra-año pero falsa para los que cruzan año (mayoría de los casos BCP).
- **Fix verificado (D18)**: el helper compara `start.year` vs `end.year`. Si son iguales, omite años (`"1 ene - 31 ene"`). Si difieren, los incluye explícitamente en ambos extremos (`"26 dic 2025 - 25 ene 2026"`).

### 2.6.9 TDD atrapó bug latente — month index out-of-bounds (D19)

- **Síntoma**: al crear los Karma specs golden de los helpers `date-format`, el test `formatPeriodRangeShortEs('2025-12-26', '2026-13-25')` (mes inválido en el end) retornó `'26 dic 2025 - 25 undefined 2026'` en vez de `null`.
- **Causa raíz**: las funciones validaban `Number.isNaN(monthIdx)` pero NO validaban el rango `0-11`. Un mes "13" → idx 12 → `MONTHS_ES_SHORT[12]` = `undefined`. Bug latente: no se manifestaba con inputs reales pero rompería silenciosamente si la BD tuviera un mes corrupto.
- **Fix verificado (D19)**: agregar guard `if (monthIdx < 0 || monthIdx > 11) return null` en los tres helpers. Tests Karma pasaron 10/10.
- **Lección**: este bug NO se descubrió con E2E manual (los datos reales nunca tienen mes 13). Solo TDD honesta con golden inputs/outputs cubre el caso. Refuerza ADR-002 (estrategia TDD + BDD pyramid).

### 2.6.6 Extracción de período + timezone shift (D13 + D14)

Hallazgo descubierto en E2E real con `examples/visa/Enero2026.PDF.pdf` (10-may-2026).

#### A) Backend regex genérico "Del...Al" matchea período de membresía (false positive)

- **Síntoma**: tras subir el PDF de Enero 2026 (ciclo 26-dic-2025 → 25-ene-2026), la lista en `/app/pdfs` mostraba "**setiembre de 2025**" como período. La fecha de upload "10 May 2026" era correcta, pero el período estaba completamente equivocado.
- **Causa raíz**: el regex original `Del\s+(\d{2}/\d{2}/\d{2,4})\s+Al\s+(\d{2}/\d{2}/\d{2,4})` matchea la **primera** ocurrencia de "Del...Al" en el texto. En el PDF BCP Visa, antes del ciclo de facturación aparece la cláusula:

  ```
  FECHA DE COBRO DE MEMBRESIA: 25/10/2026 - MONTO S/ 350.00 - PERIODO Del 01/10/2025 al 30/09/2026
  ```

  Esa cláusula se extrae primero al concatenar páginas con `pages[:2]`, y el regex la captura como `period_start = 2025-10-01`, `period_end = 2026-09-30`.

- **Fix verificado (D13)**: anclar la extracción al patrón **único e inequívoco** `NNNN-NNXX-XXXX-NNNN DD/MM/YY DD/MM/YY` que aparece en cada página debajo del header "Ciclo de Facturación". Eliminar el fallback genérico "Del...Al" para no re-introducir el falso positivo.
- **Test añadido**: `tests/unit/pdfs/test_metadata_extractor.py` asierta `period_start = date(2025, 12, 26)`, `period_end = date(2026, 1, 25)`, `card_last4 = "7703"` con el fixture real.

#### B) Frontend timezone shift al formatear `YYYY-MM-DD` con `Date` + `toLocaleDateString('es-PE')`

- **Síntoma encadenado**: incluso si el backend hubiera dado `period_start = 2025-12-26` correcto, el frontend habría mostrado "**Noviembre 2025**" (no "Diciembre 2025") en algunas localizaciones por el shift de timezone.
- **Causa raíz**: en JS, `new Date("2025-12-26")` parsea como **UTC midnight**. Al llamar `toLocaleDateString('es-PE', {month: 'long', year: 'numeric'})`, el motor aplica timezone local (Lima = UTC-5), corriendo la fecha a `2025-12-25 19:00:00`, que **coincide con el día 25** y formatea bien en este caso. PERO en el caso real del bug, `period_start = 2025-10-01` shifteado 5h hacia atrás cae en `2025-09-30`, formato "**setiembre de 2025**". Es un bug latente que se dispara según el día del período.
- **Fix verificado (D14)**: helper común que **splittea la cadena `YYYY-MM-DD`** y mapea el mes vía array `MONTHS_ES`, evitando totalmente el constructor `Date`.

```typescript
const MONTHS_ES = [
  'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
  'Julio', 'Agosto', 'Setiembre', 'Octubre', 'Noviembre', 'Diciembre',
];

export function formatPeriodEs(isoDate: string | null | undefined): string | null {
  if (!isoDate) return null;
  const [y, m] = isoDate.split('-');
  const monthIdx = Number(m) - 1;
  if (Number.isNaN(monthIdx) || monthIdx < 0 || monthIdx > 11) return null;
  return `${MONTHS_ES[monthIdx]} ${y}`;
}
```

Aplicado en `<dashboard-page>` (`latestPeriodLabel()`) y `<pdfs-list>` (`formatPeriod()`).

## 5. Testing strategy

| Layer | Tools | Coverage target |
|---|---|---|
| Backend unit (`app/pdfs/metadata_extractor.py`) | pytest + fixture PDF real | ≥80% |
| Backend integration (`app/pdfs/routes.py`) | pytest + TestClient + Postgres real (DB miluca con migration 006) + mock blob_client con `unittest.mock.AsyncMock` | All criterios spec §6 |
| E2E manual | curl + browser + cuenta Google + `examples/visa/Enero2026.PDF.pdf` | Criterios 12-17 spec §6 |

## 6. Risks / mitigations (ver spec §7)

## 7. Referencias

- spec §3-§4 (modelo de datos, decisiones).
- `framework-base@v0.1.1` (BlobProvider, dependencies).
- `auth-oauth@v0.1.1` (CurrentUser + GUC `app.current_user_id` por ADR-001).
- `examples/visa/Enero2026.PDF.pdf` (fixture E2E).
- [Azure SAS Python SDK](https://learn.microsoft.com/en-us/python/api/azure-storage-blob/azure.storage.blob#azure-storage-blob-generate-blob-sas).
