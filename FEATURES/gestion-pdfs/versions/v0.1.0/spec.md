---
feature: gestion-pdfs
artifact: spec
version: 0.1.0
status: implemented
depends_on:
  - framework-base@>=0.1.1
  - auth-oauth@>=0.1.1
---

# Spec — `gestion-pdfs@0.1.0`

## 1. Objetivo

Permitir al usuario **subir, listar, descargar y eliminar** sus estados de cuenta PDF de tarjeta de crédito desde el frontend mobile-first. Los PDFs viajan **frontend → backend → Blob privado**; el backend almacena la referencia en Postgres con RLS por usuario y deduplica por SHA-256 del contenido.

Es el feature que **alimenta de input** al feature `analisis-pdf-bcp-visa`.

## 2. Capability del negocio

> *"Desde el celular, el usuario arrastra (o selecciona) un PDF de su estado de cuenta BCP Visa al área de upload. El frontend lo envía al backend, que valida MIME `application/pdf` + tamaño (≤10MB) + magic bytes `%PDF-`, calcula SHA-256 streaming, consulta dedup `(user_id, sha256)`; si ya existe retorna referencia existente, si no almacena en Blob privado y persiste metadata en `pdfs`. El usuario ve la lista de sus PDFs con periodo, banco, tarjeta, estado, fecha. Puede descargar (URL SAS de corta duración) o eliminar (soft-delete)."*

## 3. Alcance

### 3.1 Tabla `pdfs`

```sql
CREATE TABLE pdfs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bank                TEXT NOT NULL DEFAULT 'BCP',
    card_type           TEXT NOT NULL DEFAULT 'Visa',
    card_last4          TEXT,
    period_start        DATE,                     -- apertura del ciclo
    period_end          DATE,                     -- cierre del ciclo (BCP nombra el statement por este mes)
    payment_due_date    DATE,                     -- fecha límite máxima de pago (D16)
    blob_path           TEXT NOT NULL,            -- {user_id}/{sha256}.pdf
    sha256              TEXT NOT NULL,
    size_bytes          BIGINT NOT NULL,
    original_name       TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'uploaded'
        CHECK (status IN ('uploaded', 'analyzing', 'analyzed', 'failed', 'deleted')),
    uploaded_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    analyzed_at         TIMESTAMPTZ,
    deleted_at          TIMESTAMPTZ,
    UNIQUE (user_id, sha256)
);

CREATE INDEX pdfs_user_status_idx ON pdfs (user_id, status)
    WHERE status != 'deleted';
```

Migrations:
- `006_pdfs_table.py` — tabla inicial.
- `007_pdfs_payment_due_date.py` — agrega `payment_due_date DATE` (D16).

### 3.2 Row-Level Security

```sql
ALTER TABLE pdfs ENABLE ROW LEVEL SECURITY;
CREATE POLICY pdfs_owner ON pdfs
  FOR ALL
  USING (user_id = current_setting('app.current_user_id', true)::uuid)
  WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid);
```

- **GUC `app.current_user_id`** (convención establecida en ADR-001, alineada con auth-oauth@v0.1.1).
- `current_setting(..., true)` retorna NULL si no se setea → policy fail-closed.
- En v0.1.0 el role runtime es owner (bypass RLS); fail-closed se activa cuando v0.2.0 introduzca role no-owner. Mismo trade-off documentado en `auth-oauth/plan.md §2.6 / §3.3`.

### 3.3 Blob storage layout

Container `pdfs` (creado por `BlobProvider` al boot):

```
pdfs/{user_id}/{sha256}.pdf
```

- `user_id` y `sha256` en el path → naming inmutable, dedup natural, RLS-friendly.
- Acceso solo via backend (sin keys persistentes para clients).

### 3.4 Strategy SAS por entorno (decisión cerrada D2)

| `[blob].auth_mode` | Entorno | Tipo SAS | Razón |
|---|---|---|---|
| `connection_string` | local (Azurite) | **Account-Key SAS** (`generate_blob_sas` con account_key) | Azurite NO soporta User Delegation Key (requiere Entra real) |
| `managed_identity` | dev/prod (Azure Storage) | **User Delegation SAS** (`get_user_delegation_key` + `generate_blob_sas` con UDK) | No persisten secretos; MI maneja el firmado |

Se implementa en `app/pdfs/service.py::_generate_sas_url` con branch por `auth_mode`. v0.2.0 evaluará promover a `framework/blob/sas_helper.py` cuando `analisis-pdf-bcp-visa` también lo necesite.

### 3.5 Endpoints HTTP

Bajo prefix `/pdfs` (montado en `framework/api/server.py`):

| Método | Path | Body / Query | Descripción |
|---|---|---|---|
| `POST` | `/pdfs` | `multipart/form-data` con `file` | Sube PDF; retorna `PdfDetail` con `{id, sha256, status, period_start?, period_end?, ...}` |
| `GET` | `/pdfs?limit=N&offset=M` | query | Lista paginada PDFs del usuario (RLS filtra) |
| `GET` | `/pdfs/{id}` | path | Retorna `PdfDetail` |
| `GET` | `/pdfs/{id}/download` | path | Retorna `{ url, expires_at }` con SAS 5 min TTL |
| `DELETE` | `/pdfs/{id}` | path | Soft-delete: `status='deleted'`, `deleted_at=now()`; blob persiste para Azure lifecycle |

Todos requieren `Authorization: Bearer <id_token>` validado por `resolve_oauth_user`.

### 3.6 Validaciones backend en upload

- MIME exact `application/pdf` (header Content-Type del multipart part).
- Magic bytes `%PDF-` al inicio del archivo.
- Tamaño máximo **10 MB** (10 × 1024 × 1024 bytes); excede → 413.
- SHA-256 streaming del contenido (chunks, no buffer entero — ver plan §2.2).
- Dedup `(user_id, sha256)`: si existe y `status != 'deleted'` → retorna referencia existente (idempotente).
- Si existe pero `status='deleted'` → re-activar (set `status='uploaded'`, `deleted_at=NULL`, `uploaded_at=now()`).

### 3.7 Detección automática de metadata (anclada al patrón de tarjeta BCP)

En el upload, extraer del PDF usando `pypdf` siguiendo algoritmos determinísticos anclados a la estructura conocida del estado de cuenta BCP Visa.

**Estructura observada del PDF BCP Visa (verificada con `examples/visa/Enero2026.PDF.pdf`)**:

Cabecera de cada página, debajo del texto *"Ciclo de Facturación / Número de tarjeta / Del / Al (día de cierre) / Fecha límite de pago"*:

```
NNNN-NNXX-XXXX-NNNN  DD/MM/YY  DD/MM/YY        ← línea con tarjeta + ciclo
...
ANY_DIGITS  DD/MM/YY                            ← línea con código + fecha límite de pago
```

donde:

- `NNNN-NNXX-XXXX-NNNN` — número de tarjeta con 8 dígitos enmascarados (formato fijo BCP).
- Primer `DD/MM/YY` — fecha de inicio del ciclo (campo "Del").
- Segundo `DD/MM/YY` — fecha de cierre del ciclo (campo "Al (día de cierre)").
- Tercer `DD/MM/YY` (siguiente al ciclo en el texto extraído) — fecha límite de pago.

**Ejemplo concreto del fixture** (`Enero2026.PDF.pdf`):

```
4634-03XX-XXXX-7703 26/12/25       25/01/26
...
54,363 23/02/26
```

→ `period_start = 2025-12-26`, `period_end = 2026-01-25`, `card_last4 = "7703"`, `payment_due_date = 2026-02-23`.

**Algoritmo**:

```python
_BILLING_CYCLE_RE = re.compile(
    r"(?P<card>\d{4}-\d{2}[Xx*]{2}-[Xx*]{4}-(?P<last4>\d{4}))\s+"
    r"(?P<start>\d{2}/\d{2}/\d{2})\s+"
    r"(?P<end>\d{2}/\d{2}/\d{2})"
)

_NEXT_DATE_RE = re.compile(r"(\d{2}/\d{2}/\d{2})")

# 1. Buscar ciclo (D13). Si no match → retornar {}.
# 2. Si match: avanzar el cursor al final del match y buscar el SIGUIENTE
#    DD/MM/YY en el texto remanente → ese es payment_due_date (D16).
#    Si no se encuentra → payment_due_date queda NULL (campo opcional).
# NO usar fallback genérico "Del...Al" — el PDF contiene la frase
# "PERIODO Del 01/10/2025 al 30/09/2026" en la cláusula de membresía
# anual que sería falso positivo.
```

**Failure-safe**: si pypdf falla, regex no matchea, o el PDF no es estructurado, retorna `{}` (todos los campos NULL). El feature `analisis-pdf-bcp-visa` lo intentará de nuevo con más contexto.

**Manejo de fechas DD/MM/YY → DATE**:

- Año de 2 dígitos se interpreta como `20YY`.
- Si el día/mes son inválidos, descartar ese match individual.

**Etiqueta humana del statement (D15)**:

BCP nombra cada estado de cuenta por el **mes de cierre del ciclo** (`period_end.month`), no por el mes de apertura. Esto coincide con el nombre del archivo que el banco emite (e.g. `Enero2026.PDF.pdf` para ciclo Dic 26 → Ene 25).

| Campo en BD | Para qué se usa |
|---|---|
| `period_start` | Información completa del ciclo (cuando se muestra el rango) |
| `period_end` | **Etiqueta del statement** en UI ("Enero 2026") |
| `payment_due_date` | Fecha límite máxima de pago en cards y futuras alertas |

**Manejo de timezone en frontend**:

`period_start`, `period_end`, `payment_due_date` se serializan como `"YYYY-MM-DD"` (Pydantic `date`). El frontend NO debe usar `new Date("YYYY-MM-DD")` directamente para formatear, porque JavaScript interpreta esa cadena como UTC midnight y `toLocaleDateString('es-PE', ...)` aplica timezone local (UTC-5 Lima), corriendo la fecha 5h hacia atrás y a veces cayendo en el día/mes anterior.

**Patrón aceptado** (consistente entre `<dashboard-page>` y `<pdfs-list>`):

```typescript
function formatPeriodEs(isoDate: string): string {
  // Splittear el string YYYY-MM-DD evita el bug de timezone.
  const [y, m] = isoDate.split('-');
  const month = MONTHS_ES[Number(m) - 1];
  return `${month} ${y}`;
}

// Etiqueta del statement = mes de cierre (D15):
//   formatPeriodEs(pdf.period_end) → "Enero 2026"
```

Donde `MONTHS_ES = ['Enero', 'Febrero', ..., 'Setiembre', ..., 'Diciembre']` (Setiembre con 's' por convención RAE).

Stack: `pypdf` (ya en deps) — solo extracción de texto, no parsing avanzado.

### 3.8 Frontend (Angular hub + sub-rutas, decisión cerrada D1)

`/app` se convierte en **shell layout** con sub-rutas (children):

```
/app                  → dashboard (home post-login, CTA a /app/pdfs)
/app/pdfs             → upload zone + lista de PDFs
/app/pdfs/:id         → detalle de un PDF (futuro v0.2.0; v0.1.0 solo lista)
```

Componentes nuevos:

- **`<app-shell>`** (refactor): layout con header + nav + `<router-outlet>` + logout.
- **`<dashboard-page>`** (nuevo): home post-login **reactivo al estado de PDFs del usuario** (ver §3.8.1).
- **`<pdfs-page>`** (nuevo): contiene `<pdf-upload-zone>` arriba + `<pdfs-list>` debajo.
- **`<pdf-upload-zone>`** (nuevo): drag-and-drop + input file + progress bar + error handling.
- **`<pdfs-list>`** (nuevo): cards mobile-first con badge banco + period (mes cierre) + payment_due_date + status + acciones (ver §3.8.3).

Estilo: Tailwind v4 + FontAwesome icons (ya provistos por auth-oauth setup).

#### Assets locales (D17)

Los logos de los bancos soportados viven localmente en el repo (no se referencian por URL externa). v0.1.0 soporta solo BCP:

```
/frontend/public/banks/bcp-logo.svg
```

Para futuros bancos: `<bank-code>-logo.svg` en el mismo directorio. Las cards de PDF muestran el logo correspondiente al `bank` del registro (`<pdfs-list>`).

### 3.8.1 Estados del `<dashboard-page>` (decisión D12 — dual-state)

El dashboard refleja el estado real del usuario consultando `GET /pdfs?limit=1` al montar y re-fetcheando cuando recibe el evento `pdf-uploaded` (D5) o cuando navega de vuelta desde `/app/pdfs` (via `Router.events`).

**Estado A — Sin PDFs (`count == 0`):**

- Greeting: `Hola {nombre} 👋` + `Autenticado vía {provider}`.
- Card destacado (gradient indigo→purple): título **"Sube tu primer PDF"** + copy + CTA `Ir a mis PDFs` → `/app/pdfs`.
- Tarjetas "Próximamente" (análisis automático + gastos hormiga) en estado grayscale.

**Estado B — Con PDFs (`count >= 1`):**

- Greeting idéntico.
- Card de **resumen** (mismo gradient, distinto contenido):
  - Título: **"Tus estados de cuenta"** + count: `Tienes N PDF{plural}`.
  - Último período subido (formateado en español: "Enero 2026") + fecha de upload relativa ("hace 2 días").
  - CTA principal: `Ver mis PDFs` → `/app/pdfs`.
  - CTA secundario (link text): `Subir otro PDF` → `/app/pdfs` (scrolea a upload-zone).
- Tarjetas "Próximamente" igual.
- El card "Sube tu primer PDF" **NO debe aparecer** cuando hay PDFs (evita falso negativo UX).

**Estado C — Loading (primera carga):**

- Skeleton del card destacado (no mostrar copy de Estado A para evitar flash).

**Refresh triggers:**

1. `OnInit` / `constructor()` — primera carga.
2. `ApplicationEventRegistry.on('pdf-uploaded')` — sub upload en `/app/pdfs` actualiza dashboard sin recargar.
3. `ApplicationEventRegistry.on('pdf-deleted')` (nuevo evento opcional) — si el usuario borra el único PDF, vuelve a Estado A.

**Error handling:**

- Si `GET /pdfs` falla → fallback a Estado A (asume vacío) + log warning. NO bloquear el render del dashboard.

### 3.8.2 Listado en `<pdfs-page>` — refresh post-upload

Ya cubierto por `onUploaded()` en `<pdfs-page>` que llama `loadPdfs()`. Mantener.

### 3.8.3 Card de PDF en `<pdfs-list>` (D15 + D16 + D17)

Cada card del listado muestra (mobile-first):

```
┌─────────────────────────────────────────────────────────┐
│ [BCP-logo]  Enero 2026                       [⬇] [🗑] │
│             •••• 7703  ·  Pagas hasta: 23 feb 2026     │
│             [Subido]  ·  Ciclo 26 dic - 25 ene         │
└─────────────────────────────────────────────────────────┘
```

Campos:

- **Logo del banco**: SVG local desde `/banks/<bank-code>-logo.svg` (D17). Tamaño consistente (40×40 px).
- **Título principal**: etiqueta del statement = `formatPeriodEs(period_end)` (D15). Si `period_end` es NULL → fallback a `original_name`.
- **Subline 1**: `•••• {card_last4}  ·  Pagas hasta: {DD MMM YYYY}` (D16). Si `payment_due_date` es NULL → omitir esa parte.
- **Subline 2**: badge `status` + ciclo expandido `Ciclo DD MMM - DD MMM` formateado en español sin year (year ya está en el título).
- **Acciones**: download + delete a la derecha.

Indicador visual de urgencia (opcional v0.1.0): si `payment_due_date <= hoy + 7 días` y status no es `paid`, mostrar el texto en rojo. v0.1.0 no rastrea estado `paid` — diferido a v0.2.0.

### 3.9 Eventos pub/sub (decisión cerrada D5)

Implementar mínimo `ApplicationEventRegistry` en frontend (~30 líneas) — feature 5 `analisis-pdf-bcp-visa` se enchufa sin tocar gestion-pdfs.

```typescript
// app/services/application-event-registry.service.ts
@Injectable({ providedIn: 'root' })
export class ApplicationEventRegistry {
  private readonly subject = new Subject<ApplicationEvent>();
  emit(event: ApplicationEvent): void { this.subject.next(event); }
  on<T extends ApplicationEvent>(type: T['type']): Observable<T> { ... }
}

// Al upload exitoso:
this.events.emit({ type: 'pdf-uploaded', pdfId, userId });
```

v0.1.0 emite sin subscribers (hook listo). v0.2.0+ feature 5 subscribes para auto-trigger análisis.

## 4. Decisiones cerradas

| # | Decisión | Justificación |
|---|---|---|
| D1 | **Layout `/app` = hub + sub-rutas** (children) | Escala sin refactor cuando llegan features adicionales |
| D2 | **SAS branch por `auth_mode`** en feature-service (v0.1.0); promover a framework cuando 2do consumer lo pida (v0.2.0) | YAGNI; evitar abstracción prematura |
| D3 | **`pdf-uploaded` event emit-only** v0.1.0 | Hook listo para feature 5, cero costo extra |
| D4 | **`[features]` TOML section: REMOVE** (over-engineering) | Flags sin gateways actuales; v0.2.0 evaluará si vale la pena |
| D5 | **ApplicationEventRegistry mínimo** (~30 LOC frontend) | Patrón ya documentado en plan inicial, costo cero ahora |
| D6 | **Soft-delete con re-activación al re-upload** | UX: el user recupera "borrado por error" sin perder datos |
| D7 | **SHA-256 streaming + buffer 10MB en memoria** | Aceptable para PDFs BCP típicos (1-3MB). Refactor a tempfile cuando soportemos >10MB |
| D8 | **`(user_id, sha256)` UNIQUE** para dedup per-user | Mismo PDF en dos cuentas → 2 filas, dedup solo intra-tenant |
| D9 | **Naming: `app/pdfs/routes.py`** (plural, consistente con `app/auth/routes.py`) | Convención establecida |
| D10 | **psycopg sync + dataclass + repo** (NO SQLAlchemy ORM) | Consistente con `users_repo.py`; SQLAlchemy solo para Alembic |
| D11 | **Logout local-only** (heredado de auth-oauth D11) | Sin server-side revoke en v0.1.0 |
| D12 | **`<dashboard-page>` dual-state** reactivo a count de PDFs (Estado A vacío / Estado B con resumen) | Evita falso negativo UX "Sube tu primer PDF" cuando usuario ya tiene PDFs. Hallazgo runtime documentado en plan §2.6.5 |
| D13 | **Extracción de período anclada al patrón de tarjeta enmascarada** (NO regex genérico "Del...Al") | El PDF BCP contiene frase "PERIODO Del 01/10/YYYY al 30/09/YYYY" en cláusula de membresía anual que produce falso positivo. Anclar al pattern `NNNN-NNXX-XXXX-NNNN DD/MM/YY DD/MM/YY` resuelve. Documentado en spec §3.7 + plan §2.6.6 |
| D14 | **Frontend formatea fechas `YYYY-MM-DD` splitteando string, NO `new Date()`** | `new Date("YYYY-MM-DD")` parsea como UTC y `toLocaleDateString('es-PE')` aplica TZ local (UTC-5), causando shift -1 día. Splittear evita el bug. Documentado en spec §3.7 + plan §2.6.6 |
| D15 | **Etiqueta del statement en UI = `period_end.month`** (mes de cierre del ciclo, NO de apertura) | Convención BCP: el estado de cuenta se nombra por el mes en que cierra el ciclo y se emite la facturación (e.g. "Enero 2026" para ciclo Dic 26 → Ene 25). Coincide con el `original_name` del archivo. Documentado en spec §3.7 + plan §2.6.7 |
| D16 | **Extraer `payment_due_date`** del PDF como dato accionable PFM | Es la fecha crítica para el usuario ("¿cuándo tengo que pagar?"). Extraer en v0.1.0 evita re-procesar PDFs en feature análisis. Nueva columna DB + migration 007 + render en cards |
| D17 | **Logos de bancos como assets locales** en `/frontend/public/banks/<bank-code>-logo.svg` | Evita dependencia de URLs externas (wikimedia puede mover/renombrar archivos). Facilita escalar a más bancos en Fase 3 |
| D18 | **Rango del ciclo en cards muestra años explícitos cuando cruza año** ("26 dic 2025 - 25 ene 2026"). Solo omite años cuando inicio y fin son del mismo año | Cycles BCP típicamente cruzan año (cierre día N, próximo ciclo arranca día N+1). "26 dic - 25 ene" sin años es ambiguo (¿2024-25? ¿2025-26?). El título del card ya tiene mes-año de cierre, pero el rango del ciclo necesita los años para ser unívoco. |
| D19 | **Helpers de fecha validan rango `0 ≤ monthIdx ≤ 11`** antes de indexar arrays `MONTHS_ES`/`MONTHS_ES_SHORT` | Bug latente: `Number.isNaN(monthIdx)` no protege contra mes 13 (idx 12 → `undefined`). Descubierto por TDD honesta al escribir Karma specs con golden inputs inválidos. Refuerza ADR-002. |

## 5. Fuera de alcance (explícito)

- Procesamiento/análisis del PDF (feature `analisis-pdf-bcp-visa`).
- Detección automática de banco (asumimos BCP Visa en v0.1.0).
- Multi-banco (Interbank, BBVA, Diners — Fase 3).
- Edición de metadata por el usuario.
- Compartir PDF con otros usuarios.
- OCR de PDFs escaneados (asumimos PDFs estructurados — BCP los emite así).
- Streaming upload chunked desde frontend (resumable upload, multipart). v0.1.0 sube en una sola request HTTP.
- Versioning de PDFs (mismo periodo subido dos veces → dedup por SHA hace que sean idempotentes, no se versionan).
- Vista de detalle de PDF (`/app/pdfs/:id`) — diferida a v0.2.0.
- Thumbnail de la primera página — v0.2.0.
- Frontend tests Karma exhaustivos (esqueleto, suite completa diferida).
- Test integration backend con TestClient + Azurite real — usaremos mocks de Blob para v0.1.0; tests con Azurite real cuando agreguemos Storage testcontainer.

## 6. Criterios de aceptación

1. Migration `006_pdfs_table.py` aplicada (alembic head → 006); tabla `pdfs` con FK a `users.id`, RLS policy `pdfs_owner` usando `app.current_user_id`.
2. `POST /pdfs` con PDF válido + Bearer → 200 + `PdfDetail`; blob almacenado en `pdfs/{user_id}/{sha256}.pdf`.
3. `POST /pdfs` con archivo non-PDF (`.docx`, txt, etc.) → 400 con detail informativo.
4. `POST /pdfs` con archivo > 10MB → 413.
5. `POST /pdfs` con PDF sin magic bytes `%PDF-` → 400.
6. `POST /pdfs` con mismo PDF (mismo `sha256` por mismo user) → 200 retorna referencia existente, **NO** crea segunda fila ni segundo blob.
7. `POST /pdfs` con PDF previamente soft-deleted → re-activa (`status='uploaded'`).
8. `GET /pdfs` retorna solo PDFs del usuario actual (RLS valida con role no-owner en test futuro v0.2.0; en v0.1.0 owner-bypass, filtro a nivel SQL explícito).
9. `GET /pdfs/{id}` retorna 404 si el PDF no es del usuario (RLS-style).
10. `GET /pdfs/{id}/download` retorna `{url, expires_at}` con SAS 5min TTL; URL accesible mientras válida; expira tras 5min.
11. `DELETE /pdfs/{id}` marca `status='deleted'`, subsiguientes `GET /pdfs` no lo retornan.
12. Frontend `<pdfs-page>` accesible en `/app/pdfs` (vía hub `<app-shell>`).
13. `<pdf-upload-zone>` mobile-first (375px) acepta drag-and-drop + click-to-browse, muestra progress bar.
14. `<pdfs-list>` renderea cards con period/status/fecha/acciones.
15. `ApplicationEventRegistry` emite `pdf-uploaded` tras upload exitoso (sin subscribers v0.1.0; hook listo).
16. Tests `pytest tests/ --cov=app.pdfs --cov-fail-under=80` → pass.
17. E2E manual con `examples/visa/Enero2026.PDF.pdf`: subir → ver en lista → descargar → eliminar.
18. **Dashboard dual-state (D12)**: usuario sin PDFs ve card "Sube tu primer PDF"; tras subir 1 PDF y volver a `/app` ve card "Resumen" con count + último período + CTA "Ver mis PDFs"; tras borrar el único PDF vuelve a card "Sube tu primer PDF".
19. **Extracción correcta del ciclo de facturación (D13)**: tras subir `examples/visa/Enero2026.PDF.pdf`, el PDF queda en DB con `period_start = 2025-12-26`, `period_end = 2026-01-25`, `card_last4 = "7703"`. NO debe extraerse el período de membresía (`2025-10-01 / 2026-09-30`).
20. **Frontend muestra fechas sin timezone shift (D14)**: el helper `formatPeriodEs` produce "Diciembre 2025" para `2025-12-26` y "Enero 2026" para `2026-01-25` consistentemente, sin importar la timezone del navegador.
21. **Etiqueta del statement por mes de cierre (D15)**: tras subir `Enero2026.PDF.pdf` con ciclo Dic 26 → Ene 25, tanto `<dashboard-page>` como `<pdfs-list>` muestran **"Enero 2026"** (NO "Diciembre 2025"). Coincide con el `original_name` del archivo.
22. **Extracción de `payment_due_date` (D16)**: tras subir el fixture, el PDF queda en DB con `payment_due_date = 2026-02-23`. `<pdfs-list>` muestra "Pagas hasta: 23 feb 2026" como sub-text de la card.
23. **Logo de banco local (D17)**: `<pdfs-list>` renderea el SVG `frontend/public/banks/bcp-logo.svg` en cada card como badge del banco emisor. Cero fetch a URLs externas en runtime.
24. **Rango del ciclo desambiguado por año (D18)**: para `period_start = 2025-12-26` y `period_end = 2026-01-25`, el card muestra "Ciclo **26 dic 2025 - 25 ene 2026**". Para un ciclo dentro del mismo año (e.g. `2026-02-26` → `2026-03-25`), muestra "Ciclo 26 feb - 25 mar".
25. **Helpers de fecha frontend con tests Karma (D19 + ADR-002)**: `formatPeriodEs`, `formatShortDateEs`, `formatPeriodRangeShortEs` tienen specs `*.spec.ts` golden con valores exactos y casos límite (mes inválido, año cross, null). `ng test` → 10/10 pass.

## 7. Riesgos

| Riesgo | Severidad | Mitigación |
|---|---|---|
| Upload de archivo grande timeout | Media | Tope 10MB hard; FastAPI/uvicorn default timeout suficiente |
| Memory pressure si backend lee PDF completo | Baja | Streaming + buffer in-memory OK para 10MB; refactor a tempfile si crecemos |
| Azure SAS URL leak | Media | TTL 5min mínimo riesgo; HTTPS-only en prod |
| Azurite no soporta User-Delegation SAS | Aceptado | D2 branch por `auth_mode`; local usa Account-Key SAS |
| Right-to-be-forgotten | Diferido a v0.2.0 | `DELETE /users/{id}` cascade a pdfs.deleted_at + lifecycle Blob |
| Subir PDF de banco distinto rompe analisis | Diferida a feature 5 | Workflow detecta y marca `status='failed'` con mensaje al user |
| Race condition en upload concurrente (mismo SHA) | Baja | `UNIQUE (user_id, sha256)` en DB → segunda transacción falla con `UniqueViolation` → ON CONFLICT DO NOTHING + retornar existente |

## 8. Glosario

- **SAS** (Shared Access Signature): firma criptográfica de Azure que da acceso temporal a un blob sin compartir keys persistentes.
- **Account-Key SAS**: SAS firmada con la account key del Storage Account. Funciona en Azurite local.
- **User Delegation SAS (UDK)**: SAS firmada con una credential temporal obtenida del Storage Account usando Managed Identity. Requiere Entra real, no funciona en Azurite.
- **Soft-delete**: marca lógica (`status='deleted'`); el blob físico persiste y se mueve a Cool/Archive vía lifecycle Azure (futuro).
- **Magic bytes**: primeros bytes del archivo identificadores del formato (`%PDF-` para PDF).
- **Dedup**: detección de archivos idénticos por hash (SHA-256) para evitar duplicar Blob + DB rows.

## 9. Implementación — capas y status

| Capa | Estado | Output |
|---|---|---|
| **1** — Backend tabla + RLS + repository | ⏸ PENDING | Migration 006 + `app/pdfs/repository.py` (psycopg sync) |
| **2** — Backend service + routes + tests | ⏸ PENDING | `service.py` (upload + list + download SAS + delete) + `routes.py` + Pydantic schemas + tests |
| **3** — Frontend service + types | ⏸ PENDING | `pdfs.service.ts` + `pdf.model.ts` |
| **4** — Frontend hub refactor + components | ⏸ PENDING | `<app-shell>` con `<router-outlet>` + nav + `<dashboard-page>` + `<pdfs-page>` + `<pdf-upload-zone>` + `<pdfs-list>` |
| **5** — E2E + cierre | ⏸ PENDING | Test con `Enero2026.PDF.pdf` + snapshot `versions/v0.1.0/` + CHANGELOG `[0.1.0]` |

## 10. Referencias

- `framework-base@v0.1.1` — `BlobProvider`, `dependencies`, `CurrentUserDep`.
- `auth-oauth@v0.1.1` — `CurrentUser`, GUC `app.current_user_id` (ADR-001).
- `docs/adrs/ADR-001-rls-guc-namespace.md` — decisión RLS GUC.
- Sample PDF de referencia: `examples/visa/Enero2026.PDF.pdf`.
- [Azure Blob SAS docs](https://learn.microsoft.com/en-us/azure/storage/blobs/sas-service-create-python).
- [pypdf docs](https://pypdf.readthedocs.io/) para extracción de texto.
