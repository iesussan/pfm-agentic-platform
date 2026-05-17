---
feature: qa-e2e
artifact: spec
version: 0.1.0
status: implemented
depends_on:
  - framework-base@>=0.1.1
  - auth-oauth@>=0.1.2     # requiere migration 008 (provider CHECK extendido)
  - gestion-pdfs@>=0.1.0
  - adr-002       # Testing strategy pyramid
  - adr-003       # Test resolver security pattern
---

# Spec — `qa-e2e@0.1.0`

## 1. Objetivo

Establecer la **suite de tests E2E con Playwright** del proyecto, cumpliendo la capa BDD de la pirámide definida en ADR-002. v0.1.0 cubre 20 de los 25 criterios de aceptación de `gestion-pdfs@v0.1.0` (los 5 restantes están cubiertos por capas inferiores — unit/integration) y deja la infraestructura lista para que cada feature nuevo agregue sus propios specs aquí.

No es un feature de negocio para el usuario final; es **infraestructura de QA**.

## 2. Capability del proyecto

> *"Antes de cada PR o release, cualquier developer puede correr `npm run e2e` en local y obtener señal en <3 min sobre si los flujos críticos del usuario siguen funcionando. Si rompo algo, el test rojo me señala el escenario y el paso exacto antes de que llegue a producción."*

## 3. Alcance

### 3.1 Stack

| Pieza | Decisión |
|---|---|
| Framework E2E | **Playwright** (`@playwright/test >=1.49`) |
| Browser default | Chromium (Firefox y WebKit diferidos a v0.2.0) |
| Format de specs | Playwright nativo (TS) con assertions Jasmine-style |
| Estructura | `frontend/e2e/specs/<feature>/*.spec.ts` |
| Fixtures | `frontend/e2e/fixtures/` |
| Helpers | `frontend/e2e/helpers/` |
| CI | **Diferido a v0.2.0** — v0.1.0 solo local |

### 3.2 Test Auth Resolver — ruta de autenticación test-only (ADR-003)

El backend ya soporta `[auth].resolver` como módulo Python plug-and-play (config en TOML). El resolver de test vive en archivo separado:

```
backend/src/framework/auth/test_resolver.py    ← solo activo en config test
backend/src/framework/auth/oauth_resolver.py   ← prod intocado
```

**Contrato del test resolver** (alineado con `oauth_resolver.resolve_oauth_user`):

1. Extrae bearer del `Authorization` header. Formato esperado: JWT estructuralmente válido (header.payload.signature) con `alg: "none"` en header y sin validación de firma.
2. Decodifica el `payload` (base64) para obtener claims `sub`, `email`, `name`.
3. Resuelve el `user_id`:
   - Hace lookup en cache process-local por `sub`.
   - Cache miss → ejecuta `INSERT ... ON CONFLICT DO UPDATE` directo en tabla `users` con `provider = 'test'`, `provider_subject = sub`, vía SQL raw (NO usa `users_repo.upsert_on_login` porque ese método valida `provider in {"google","microsoft"}` — lo cual es correcto que rechace "test" en código productivo).
   - Cachea `(sub, user_id)` para el resto del proceso.
4. Setea la GUC `app.current_user_id = user_id` (ADR-001) en cada request — esto se hace en `users_repo._set_rls_user` que ya invocan los repos. NO es responsabilidad del resolver setear la GUC.
5. Retorna `CurrentUser(user_id=..., email=..., name=..., last_name="", auth_scheme="test")`.

**Defense-in-depth (5 capas activas en v0.1.0 + 1 documentada como deuda)**:

| L | Protección | Estado v0.1.0 |
|---|---|---|
| L1 | Código del test resolver vive en archivo separado (`test_resolver.py`). NO modifica `oauth_resolver.py` ni `users_repo.py`. | ✅ activa |
| L2 | Solo se activa si config TOML apunta explícitamente `[auth].resolver = "framework.auth.test_resolver:resolve_test_user"`. `local.toml`, `sample.toml`, `prod.toml` (futuro) apuntan al oauth_resolver real. | ✅ activa |
| L3 | Runtime guard en `import-time`: si `settings.app.environment == "prod"` → `RuntimeError("test_resolver loaded in prod — refusing")`. Backend no arranca. | ✅ activa |
| L4 | Loud logging en boot: al primer request al resolver, log `⚠️ TEST AUTH RESOLVER ACTIVE — DO NOT EXPOSE PUBLICLY ⚠️` formato banner ASCII. | ✅ activa |
| L5 | CI gate — workflow de release ejecuta `grep -rE "test_resolver" config/prod*.toml` y aborta si encuentra match. | ⏸ **deuda v0.2.0** (CI no existe aún) |
| L6 | Docker multi-stage: imagen prod elimina `test_resolver.py` del binary. | ⏸ **deuda v0.2.0** (deploy Azure no implementado) |

L5 y L6 quedan **explícitamente registradas como deuda** en ADR-003 (no son promesas vacías). L1-L4 son suficientes para v0.1.0 en desarrollo local.

**Config dedicada** `config/playwright.toml`:

```toml
[app]
environment = "local"   # NUNCA "prod"

[auth]
resolver = "framework.auth.test_resolver:resolve_test_user"

# resto del config = local.toml (DB local, Blob Azurite)
```

### 3.3 Estructura de tests por feature

```
frontend/e2e/
├── playwright.config.ts
├── global-setup.ts                      # valida prerequisitos + limpia DB de test users
├── global-teardown.ts                   # limpia DB de test users
├── fixtures/
│   ├── pdfs/
│   │   └── Enero2026.PDF.pdf            # copy (NO symlink) de examples/visa/ — Windows-friendly
│   ├── users.ts                         # test user UUIDs
│   └── factories.ts                     # generadores on-the-fly: large.pdf, non-pdf.txt, invalid-magic.pdf
├── helpers/
│   ├── auth.ts                          # loginAs(page, userId, optionalEmail)
│   └── pdfs-api.ts                      # uploadPdfViaApi, listPdfsViaApi, deletePdfsForUser
└── specs/
    └── gestion-pdfs/
        ├── upload.spec.ts               # criterios 2, 3, 4, 5
        ├── dedup.spec.ts                # criterios 6, 7
        ├── list-rls.spec.ts             # criterios 8, 9
        ├── download.spec.ts             # criterio 10
        ├── delete.spec.ts               # criterio 11
        ├── ui-hub.spec.ts               # criterios 12, 13, 14
        ├── dashboard-dual-state.spec.ts # criterio 18
        ├── metadata-display.spec.ts     # criterios 19, 21, 22, 23, 24
        └── events.spec.ts               # criterio 15
```

### 3.4 Helpers obligatorios

**`helpers/auth.ts`** — `loginAs` genera un JWT estructuralmente válido:

```typescript
export async function loginAs(
  page: Page,
  userId: string,
  options?: { email?: string; name?: string; picture?: string },
): Promise<void> {
  // 1. Construir JWT estructuralmente válido (3 partes con dots).
  //    AuthService.decodeJwtPayload() requiere parts.length === 3.
  const header = base64UrlEncode({ alg: 'none', typ: 'JWT' });
  const payload = base64UrlEncode({
    sub: userId,
    email: options?.email ?? `test-${userId.slice(0, 8)}@miluca.local`,
    name: options?.name ?? 'Test User',
    picture: options?.picture ?? '',
    iss: 'miluca-test',
    exp: Math.floor(Date.now() / 1000) + 3600,
  });
  const fakeJwt = `${header}.${payload}.test-signature`;

  // 2. Persistir en localStorage ANTES de la primera navegación.
  await page.addInitScript(
    ({ token }) => {
      localStorage.setItem('miluca.auth.token', token);
      localStorage.setItem('miluca.auth.provider', 'google');
    },
    { token: fakeJwt },
  );

  // 3. Navegar a /app y esperar que el shell esté montado.
  await page.goto('/app');
  await page.locator('app-app-shell').waitFor({ state: 'visible' });
}
```

El resolver backend decodifica el mismo payload (sin validar firma) y resuelve el `user_id` a partir de `sub`.

**`helpers/pdfs-api.ts`**: wrappers HTTP con el mismo bearer fake. Usado en setup/teardown para no hacer UI clicks innecesarios.

### 3.5 Mapeo criterios `gestion-pdfs` → specs Playwright

Cobertura total: **20 de 25 criterios** cubiertos por Playwright. Los 5 restantes (1, 16, 17, 20, 25) están cubiertos por capas inferiores de la pirámide (migration test, pytest, manual E2E, Karma).

| Criterio gestion-pdfs | Capa que cubre | Spec/Test |
|---|---|---|
| 1 — Migration 006 + RLS | Integration backend | (existing pytest) |
| 2 — POST /pdfs válido → 200 | Playwright | `upload.spec.ts::"sube PDF válido vía drag-drop"` |
| 3 — non-PDF → 400 | Playwright | `upload.spec.ts::"rechaza .txt con mensaje claro"` |
| 4 — > 10MB → 413 | Playwright | `upload.spec.ts::"rechaza archivo > 10MB"` |
| 5 — sin magic bytes → 400 | Playwright | `upload.spec.ts::"rechaza .pdf falso (magic bytes inválidos)"` |
| 6 — dedup mismo SHA | Playwright | `dedup.spec.ts::"re-upload retorna mismo id, no duplica"` |
| 7 — re-activar soft-deleted | Playwright | `dedup.spec.ts::"re-upload tras delete reactiva el PDF"` |
| 8 — GET /pdfs RLS por user | Playwright | `list-rls.spec.ts::"userA no ve PDFs de userB"` |
| 9 — GET /pdfs/{id} 404 si no es owner | Playwright | `list-rls.spec.ts::"userA pide pdf de userB → 404"` |
| 10 — SAS URL 5min TTL | Playwright | `download.spec.ts::"URL SAS descarga el PDF original"` |
| 11 — DELETE → soft-delete | Playwright | `delete.spec.ts::"delete oculta el PDF de la lista"` |
| 12 — `/app/pdfs` accesible | Playwright | `ui-hub.spec.ts::"nav 'Mis PDFs' va a /app/pdfs"` |
| 13 — `<pdf-upload-zone>` drag-drop + progress | Playwright | `ui-hub.spec.ts::"upload muestra progress bar"` |
| 14 — `<pdfs-list>` renderea cards | Playwright | `ui-hub.spec.ts::"lista muestra cards con campos esperados"` |
| 15 — `pdf-uploaded` event | Playwright | `events.spec.ts::"upload en /app/pdfs refresca /app sin reload"` |
| 16 — pytest pass | pytest | (pre-condición) |
| 17 — E2E con `Enero2026.PDF.pdf` | Playwright | (todos los specs usan ese fixture) |
| 18 — Dashboard dual-state D12 | Playwright | `dashboard-dual-state.spec.ts` (Estado A, B, transición) |
| 19 — Extracción correcta D13 | Playwright (vía UI) | `metadata-display.spec.ts::"título card = Enero 2026 tras subir el fixture"` |
| 20 — Sin TZ shift D14 | Karma | (existing unit test) |
| 21 — Etiqueta close-month D15 | Playwright | `metadata-display.spec.ts::"título = mes de cierre"` |
| 22 — payment_due_date D16 | Playwright | `metadata-display.spec.ts::"muestra 'Pagas hasta: 23 feb 2026'"` |
| 23 — Bank logo local D17 | Playwright | `metadata-display.spec.ts::"renderea /banks/bcp-logo.svg sin fetch externo"` |
| 24 — Cycle year disambig D18 | Playwright | `metadata-display.spec.ts::"Ciclo 26 dic 2025 - 25 ene 2026"` |
| 25 — Karma tests pass | Karma | (pre-condición) |

Total Playwright: **9 archivos spec, ≥ 20 escenarios `test()`**.

### 3.6 Test users (fixtures)

```typescript
// frontend/e2e/fixtures/users.ts
export const TEST_USERS = {
  userA: '11111111-1111-1111-1111-111111111111',
  userB: '22222222-2222-2222-2222-222222222222',
} as const;
```

UUIDs reservados. Garantía operativa: `global-setup.ts` ejecuta cleanup de PDFs de estos users antes del run. `global-teardown.ts` repite el cleanup al final.

Los UUIDs **no se hardcodean en `local.toml`** ni en código productivo. Solo el `test_resolver` los acepta (vía decode del JWT fake) y solo si la config apunta a él.

### 3.7 Selectores Playwright (sin `data-testid` en v0.1.0)

Para mantener "cero cambios funcionales en gestion-pdfs" (criterio 14), los specs usan **selectores semánticos** de Playwright, no `data-testid`:

| Tipo | Ejemplo |
|---|---|
| Role | `page.getByRole('link', { name: 'Mis PDFs' })` |
| Text | `page.getByText('Enero 2026')` (regex para tolerancia: `/Enero 2026/`) |
| Label | `page.getByLabel('Subir PDF')` |
| Alt | `page.locator('img[alt="BCP logo"]')` |
| Component selector | `page.locator('app-pdfs-list article').first()` |

**Trade-off**: cambios de copy en gestion-pdfs (e.g. "Enero 2026" → "Estado de Enero 2026") rompen los specs por text-match. Aceptable; los rompimientos son señal de "spec qa-e2e debe actualizarse junto con el cambio de copy", lo cual es honesto.

`data-testid` se difiere a v0.2.0 si la fragilidad de text-match se vuelve molesta. Sería un PATCH bump de gestion-pdfs (mejora de testabilidad, no funcional).

### 3.8 Global setup / teardown (Playwright)

```typescript
// global-setup.ts
async function globalSetup(): Promise<void> {
  // 1. Validar prerequisitos
  await assertBackendUp('http://localhost:8000/health/readiness');
  await assertFrontendUp('http://localhost:4200/');
  await assertBackendUsesTestResolver(); // GET /health/auth-mode → 'test'

  // 2. Limpiar test users
  for (const uid of Object.values(TEST_USERS)) {
    await fetch('http://localhost:8000/pdfs/_test/cleanup', {
      method: 'POST',
      headers: { Authorization: `Bearer ${makeFakeJwt(uid)}` },
    });
  }
}
```

El endpoint `POST /pdfs/_test/cleanup` se expone **solo si el test_resolver está activo** (gate adicional). Borra todos los PDFs del user actual + cleanup del Blob. Implementado en `app/pdfs/routes.py` con guard runtime.

### 3.9 Comandos npm

```json
"scripts": {
  "e2e": "playwright test",
  "e2e:ui": "playwright test --ui",
  "e2e:install": "playwright install chromium"
}
```

Pre-requisitos para correr `npm run e2e` (validados por `global-setup.ts`):

1. Postgres y Azurite levantados (containers Apple).
2. Backend corriendo con `MILUCA_CONFIG_PATH=config/playwright.toml`.
3. Frontend `ng serve` con `apiUrl` apuntando al backend de test.
4. Migration `head` aplicada.

`global-setup` valida cada pre-req con un healthcheck dedicado y aborta con mensaje claro si alguno falta.

### 3.10 Endpoint test-only `POST /pdfs/_test/cleanup`

Solo expuesto cuando `test_resolver` está activo. Validación:

```python
@router.post("/_test/cleanup", status_code=204)
async def cleanup_test_user(
    user: CurrentUserDep,
    repo: PdfsRepoDep,
    blob: BlobClientDep,
) -> None:
    if get_settings().auth.resolver != "framework.auth.test_resolver:resolve_test_user":
        raise HTTPException(status_code=404, detail="not found")
    # Borrado HARD (no soft-delete) + cleanup blob
    for pdf in repo.find_all_by_user(user.user_id, limit=1000):
        await blob_delete_if_exists(blob, pdf.blob_path)
    repo.hard_delete_all_by_user(user.user_id)
```

`hard_delete_all_by_user` es método nuevo en `PdfsRepo` (DELETE FROM pdfs WHERE user_id = ...), **NO disponible vía API en prod** porque el endpoint solo existe en el router con el guard runtime.

## 4. Decisiones cerradas

| D-id | Decisión | Justificación | Versión |
|---|---|---|---|
| D1 | **Playwright** sobre Cypress / WebDriver | Stable API, paralelización nativa, mejor DX en TS, fixtures y traces incluidos | spec@0.1.0 |
| D2 | **Test resolver pluggable** vía config TOML (§3.2) | Aprovecha patrón existente; sin toggle en código real; defense-in-depth L1-L4 activas, L5+L6 documentadas como deuda. Referencia ADR-003. | spec@0.1.0 |
| D3 | **Scope v0.1.0 = 20 criterios E2E** (resto cubierto por capas inferiores) | Cobertura completa de gestion-pdfs vía la capa apropiada de la pirámide | spec@0.1.0 |
| D4 | **Test resolver usa SQL raw** (no `users_repo.upsert_on_login`) | El método real valida `provider in {"google","microsoft"}` por correctitud. Insertar con SQL raw evita relajar la validación productiva | spec@0.1.0 |
| D5 | **`provider = 'test'`** en filas de test_users | Distinguible vía SQL (`WHERE provider != 'test'`) para excluir test data de reportes | spec@0.1.0 |
| D6 | **JWT estructuralmente válido en `loginAs`** (alg=none, 3 partes con dots) | Frontend `AuthService.decodeJwtPayload` requiere `parts.length === 3`; payload claims poblan UI (avatar, name) | spec@0.1.0 |
| D7 | **Sin `data-testid` en v0.1.0** — usar selectores semánticos Playwright | Mantiene "cero cambios en gestion-pdfs"; trade-off de fragilidad por text-match aceptado | spec@0.1.0 |
| D8 | **Fixtures con `fs.copyFileSync`** (no symlink) | Windows-friendly; symlinks requieren dev mode en Windows | spec@0.1.0 |
| D9 | **CI deferred a v0.2.0** | Local-first; CI requiere mover containers a services | spec@0.1.0 |
| D10 | **Solo Chromium** en v0.1.0 | Multi-browser duplica tiempo; bajo riesgo de divergencia | spec@0.1.0 |
| D11 | **Cleanup vía `global-setup` + endpoint test-only** | Determinista; falla rápido si pre-req no está OK | spec@0.1.0 |
| D12 | **Cache de resolver en `test_resolver`** (in-memory por proceso) | Evita DB write por request; mismo patrón que `_lookup_cache` en oauth_resolver | spec@0.1.0 |
| D13 | **Schema productivo extiende `users_provider_chk` a `IN ('google','microsoft','test')`** vía `auth-oauth@v0.1.2` migration 008 — NO se crea tabla separada ni se contamina `provider='google'` | E2E tests requieren filas reales en la tabla productiva. `provider='test'` es semánticamente correcto y queryable. Seguridad NO depende del CHECK (defensas reales en ADR-003 L1-L4). Test users distinguibles sin patrones email frágiles. La migration pertenece a `auth-oauth` por ownership del schema. | spec@0.1.0 |

### 4.1 Mitigaciones obligatorias asociadas a D13

Estas mitigaciones deben verificarse antes de aprobar `tasks.md` y mantenerse vigentes mientras `'test'` esté permitido en el schema productivo:

1. **Test resolver disabled by default**: `config/local.toml`, `config/sample.toml` y futuro `config/prod.toml` apuntan `[auth].resolver` al `oauth_resolver` productivo. Solo `config/playwright.toml` apunta al test resolver.
2. **Test resolver gated por environment + secret/header controls**: ADR-003 L1-L4 (archivo separado, config explícita, runtime guard `if env=='prod' raise`, loud logging). L5-L6 deuda trazada.
3. **`provider='test'` documentado como interno/reservado**: ningún flujo de UI productivo permite crear filas con `provider='test'`. Único path es el test resolver gated por config.
4. **Real-user metrics filtran `provider IN ('google', 'microsoft')`**: convención obligatoria en cualquier query de métricas, reporting, exports o BI. Referenciada también en `auth-oauth/spec.md §4.1`.
5. **Cleanup endpoint elimina test-owned data safely**: `POST /pdfs/_test/cleanup` con guard runtime (404 si resolver no es test). `global-setup.ts` y `global-teardown.ts` lo invocan para garantizar determinismo entre runs.

## 5. Fuera de alcance (explícito)

- CI integration (GitHub Actions, Azure Pipelines). **Diferido a v0.2.0**.
- Cross-browser (Firefox, WebKit). v0.2.0.
- Mobile viewport tests. v0.2.0.
- Performance / load testing (k6, artillery). Feature distinto.
- Visual regression (Percy, screenshot diff). v0.2.0.
- Tests de feature `analisis-pdf-bcp-visa`. Se agregan en su propio milestone (`qa-e2e@v0.2.0` o `v0.3.0`).
- L5 (CI gate grep) y L6 (Docker multi-stage). Tracked en ADR-003 como deuda.
- Agregar `data-testid` a gestion-pdfs. v0.2.0 si selectores semánticos se vuelven frágiles.

## 6. Criterios de aceptación

1. `frontend/e2e/playwright.config.ts` existe; `npx playwright test --list` retorna ≥ 20 escenarios distribuidos en 9 archivos spec (uno por dominio).
2. `backend/src/framework/auth/test_resolver.py` existe con:
   - Runtime guard `if get_settings().app.environment == "prod": raise RuntimeError(...)` al import.
   - Cache in-memory por proceso (`sub` → `user_id`).
   - SQL raw para upsert de user con `provider='test'`.
3. `config/playwright.toml` apunta `[auth].resolver = "framework.auth.test_resolver:resolve_test_user"` y `[app].environment = "local"`.
4. `config/local.toml` y `config/sample.toml` siguen apuntando a `framework.auth.oauth_resolver:resolve_oauth_user`. `git diff` no muestra modificaciones a esos archivos.
5. Backend boot con `MILUCA_CONFIG_PATH=config/playwright.toml` muestra banner `⚠️ TEST AUTH RESOLVER ACTIVE ⚠️` al primer request.
6. Backend boot con config que apunta a `test_resolver` y `[app].environment = "prod"` aborta con `RuntimeError("test_resolver loaded in prod — refusing")`.
7. `helpers/auth.ts::loginAs(page, TEST_USERS.userA)`:
   - Persiste un JWT con 3 partes en `localStorage['miluca.auth.token']`.
   - Tras `page.goto('/app')`, `app-app-shell` está montado y `AuthService.isAuthenticated()` es true.
8. `global-setup.ts` valida los 4 pre-requisitos y aborta con mensaje claro si alguno falla.
9. `global-setup.ts` y `global-teardown.ts` dejan tablas `pdfs` y `users` libres de test users.
10. **20 escenarios Playwright pasan en local** mapeando los 20 criterios de §3.5.
11. `npx playwright test` ejecuta el suite completo en **< 3 min** en local (Mac M-series).
12. ADR-003 (`docs/adrs/ADR-003-test-resolver-security.md`) documenta el patrón con las 6 capas (L1-L4 activas, L5+L6 deuda), rationale OWASP, y mitigation por capa.
13. `frontend/e2e/README.md` describe cómo arrancar el suite (4 pre-requisitos + comandos npm).
14. Cero cambios funcionales en `gestion-pdfs`. Permitido: agregar método `hard_delete_all_by_user` a `PdfsRepo` y endpoint `_test/cleanup` (gated por resolver activo).
15. Endpoint `POST /pdfs/_test/cleanup` retorna 404 si `[auth].resolver` no apunta a `test_resolver`.

## 7. Riesgos

| Riesgo | Severidad | Mitigación |
|---|---|---|
| Test resolver activado por error en prod | **Alta** | L1-L4 activas; L5+L6 deuda explícita en ADR-003 |
| Test cleanup endpoint expuesto en prod | **Alta** | Gate runtime `if resolver != test → 404`; mismo principio L2 |
| Tests flaky por race conditions UI ↔ API | Media | Helpers usan `waitFor` semánticos, no `waitForTimeout` |
| Fragilidad por text-match selectors | Media | Documentada en D7; aceptada como trade-off; D7 reversible a `data-testid` en v0.2.0 |
| Tiempo de ejecución crece con features | Media | Paralelización Playwright nativa; tag `@smoke` para subset rápido (v0.2.0) |
| Test users colisionan con datos reales | Baja | UUIDs `11111111-...` y `22222222-...` improbables de generar por `gen_random_uuid()`; `provider='test'` adicional discrimina |

## 8. Golden data

Fixture canónico: `examples/visa/Enero2026.PDF.pdf` (copiado, no symlinked, a `frontend/e2e/fixtures/pdfs/`).

Asserts golden ejecutados por el suite contra ese fixture:

| Campo | Valor esperado |
|---|---|
| `period_start` (en DB / API) | `2025-12-26` |
| `period_end` (en DB / API) | `2026-01-25` |
| `card_last4` (en DB / API) | `"7703"` |
| `payment_due_date` (en DB / API) | `2026-02-23` |
| UI título card | `"Enero 2026"` |
| UI sub-text línea 1 | regex `/Visa.*•••• 7703.*Pagas hasta: 23 feb 2026/` |
| UI sub-text línea 2 | regex `/Ciclo 26 dic 2025 - 25 ene 2026/` |
| Dashboard Estado B label | `"Último período: Enero 2026"` |

## 9. Glosario

- **Test resolver**: módulo Python que implementa el contrato `CurrentUserDep` sin validar firmas OAuth. Es una ruta de autenticación test-only, controlada por config TOML y aislada del path productivo.
- **Helper `loginAs`**: función Playwright que construye un JWT estructuralmente válido y lo persiste en localStorage antes de navegar.
- **Defense-in-depth**: principio de aplicar múltiples capas de seguridad independientes para que la falla de una no comprometa el sistema.
- **Test-only endpoint**: endpoint expuesto solo cuando el resolver de test está activo. Gated en runtime por chequeo de config.

## 10. Implementación — capas y orden

| Capa | Descripción | Output |
|---|---|---|
| **1** | ADR-003 + `test_resolver.py` + `config/playwright.toml` + endpoint `_test/cleanup` + `hard_delete_all_by_user` | Resolver carga OK con guard de prod; banner se muestra en logs |
| **2** | Playwright install + `playwright.config.ts` + `global-setup` + helpers (`auth.ts`, `pdfs-api.ts`, `factories.ts`) + 1 spec smoke | `npx playwright test --list` retorna ≥ 1 spec; smoke pasa |
| **3** | 9 archivos spec con 20 escenarios distribuidos según §3.5 | 20/20 escenarios verdes |
| **4** | README + cierre (snapshot v0.1.0 + CHANGELOG fechado + SQL todos done) | Feature en `status: implemented` |

Orden estricto: Capa 1 antes que Capa 2 (Playwright depende del resolver). ADR-003 antes de aprobar plan/tasks.

## 11. Referencias

- `docs/adrs/ADR-002-testing-strategy.md` (pirámide testing).
- `docs/adrs/ADR-003-test-resolver-security.md` (a crear como parte de Capa 1).
- `FEATURES/gestion-pdfs/spec.md §6` (25 criterios target).
- `FEATURES/auth-oauth/spec.md` (resolver pluggable contract; `[auth].resolver`).
- `backend/src/framework/auth/oauth_resolver.py` (referencia del patrón a paralelizar).
- `backend/src/framework/auth/users_repo.py` (`upsert_on_login` valida provider — por eso usamos SQL raw en test_resolver).
- `backend/src/framework/config.py` (`AppCfg.environment: Literal["local","dev","prod"]`).
- [Playwright docs](https://playwright.dev/docs/intro).
- [Playwright best practices — locators](https://playwright.dev/docs/best-practices#use-locators).
- [OWASP Top 10 — A07:2021](https://owasp.org/Top10/A07_2021-Identification_and_Authentication_Failures/).
