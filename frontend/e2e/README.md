# qa-e2e — Suite Playwright E2E

Suite de tests E2E para el proyecto. Implementa la capa BDD de la pirámide
de testing definida en [ADR-002](../../docs/adrs/ADR-002-testing-strategy.md).

Cobertura v0.1.0: 20 de 25 criterios de aceptación de `gestion-pdfs@v0.1.0`
vía **22 escenarios distribuidos en 9 archivos spec**.

## Pre-requisitos

Antes de correr la suite, asegurate que estos 4 servicios estén levantados:

### 1. Postgres + Azurite

```bash
# Apple Container Runtime
container start postgres-18
container start miluca-azurite
```

### 2. Backend con config Playwright

**Importante**: el backend debe usar `config/playwright.toml` (NO `local.toml`).
Esta config activa el `test_resolver` que acepta JWTs estructurales sin
validar firma. Defense-in-depth gated por environment + runtime checks
(ver [ADR-003](../../docs/adrs/ADR-003-test-resolver-security.md)).

```bash
cd backend/src
MILUCA_CONFIG_PATH=$PWD/../../config/playwright.toml \
  uv run uvicorn framework.api.server:app --host 127.0.0.1 --port 8000
```

Cuando el resolver de test se activa, el primer request a `/pdfs` muestra
un banner en logs:

```
⚠️  TEST AUTH RESOLVER ACTIVE — DO NOT EXPOSE PUBLICLY  ⚠️
```

### 3. Frontend dev server

```bash
cd frontend
npx ng serve --port 4200 --host 127.0.0.1
```

### 4. Migrations aplicadas

```bash
cd backend
MILUCA_CONFIG_PATH=$PWD/../config/local.toml uv run alembic upgrade head
# Debe llegar a 008 (head)
```

## Comandos

```bash
# Ejecutar toda la suite (headless)
npm run e2e

# Modo UI interactivo (para debugging)
npm run e2e:ui

# Re-instalar Chromium si hace falta
npm run e2e:install

# Correr un solo spec
npx playwright test --config=e2e/playwright.config.ts upload.spec.ts

# Filtrar por nombre (--grep)
npx playwright test --config=e2e/playwright.config.ts --grep "AC-22"

# Ver el último reporte HTML
npx playwright show-report
```

## Estructura

```
frontend/e2e/
├── playwright.config.ts        # Chromium, workers=1, traces on failure
├── global-setup.ts             # 4 healthchecks + cleanup userA/B antes del run
├── global-teardown.ts          # cleanup userA/B después del run
├── fixtures/
│   ├── pdfs/Enero2026.PDF.pdf  # copy de examples/visa/ (D8 — no symlink)
│   ├── users.ts                # UUIDs userA/userB reservados
│   └── factories.ts            # makeNonPdf, makeInvalidMagicPdf, makeLargePdf, makeAlteredPdf
├── helpers/
│   ├── auth.ts                 # loginAs(page, userKey) + makeUserJwt + makeFakeJwt
│   └── pdfs-api.ts             # uploadPdfViaApi, listPdfsViaApi, deletePdfsForUser
└── specs/gestion-pdfs/
    ├── upload.spec.ts           # AC 2, 3, 4, 5
    ├── dedup.spec.ts            # AC 6, 7
    ├── list-rls.spec.ts         # AC 8, 9
    ├── download.spec.ts         # AC 10
    ├── delete.spec.ts           # AC 11
    ├── ui-hub.spec.ts           # AC 12, 13, 14
    ├── events.spec.ts           # AC 15
    ├── dashboard-dual-state.spec.ts  # AC 18 (D12)
    └── metadata-display.spec.ts      # AC 19, 21, 22, 23, 24
```

## Patrones

### Test users reservados

Los UUIDs `11111111-…` (userA) y `22222222-…` (userB) están reservados.
Solo el `test_resolver` los acepta (vía decode del JWT fake), y solo cuando
la config TOML apunta a él. No se hardcodean en `local.toml` ni código
productivo.

### `loginAs(page, userKey)`

Persiste un JWT alg=none de 3 partes en `localStorage` antes de la primera
navegación a `/app`. Estructura aceptada por `AuthService.decodeJwtPayload()`
del frontend.

```typescript
import { loginAs } from '../../helpers/auth';

test('mi test', async ({ page }) => {
  await loginAs(page, 'userA');
  // ahora estamos en /app con el shell montado y user activo
});
```

### Setup vía API (más rápido que clic-clic)

Cuando un spec necesita partir con PDFs ya cargados, usar `uploadPdfViaApi`
en lugar de UI:

```typescript
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { uploadPdfViaApi } from '../../helpers/pdfs-api';

const SAMPLE_PDF = resolve(__dirname, '../../fixtures/pdfs/Enero2026.PDF.pdf');

test.beforeEach(async () => {
  await deletePdfsForUser('userA');
  await uploadPdfViaApi('userA', 'a.pdf', readFileSync(SAMPLE_PDF));
});
```

### Selectores semánticos (sin data-testid)

v0.1.0 no usa `data-testid` para mantener "cero cambios en gestion-pdfs"
(D7). Usar selectores de Playwright nativos:

| Tipo | Ejemplo |
|---|---|
| Nav links (evita colisión con CTAs en dashboard) | `page.locator('nav').getByRole('link', { name: /Mis PDFs/i })` |
| Headings (distingue de copy con mismo texto) | `page.getByRole('heading', { name: /Tus estados de cuenta/i })` |
| Inputs file | `page.locator('input[type="file"]')` |
| Component selectors | `page.locator('app-pdfs-list article').first()` |

## Cómo agregar nuevos specs

1. Crear `specs/<feature>/<topic>.spec.ts`.
2. Cada `test()` debe documentar qué criterio AC-N cubre.
3. Usar `loginAs` en `beforeEach` o al inicio del test.
4. Hacer cleanup vía `deletePdfsForUser` en `beforeEach`.
5. Run local con `npm run e2e -- --grep "<topic>"`.

## Troubleshooting

### `❌ Backend NO está usando test resolver. Endpoint _test/cleanup → 404`

El backend está corriendo con `local.toml` (resolver productivo). Re-arrancalo
con `MILUCA_CONFIG_PATH=config/playwright.toml`.

### `❌ Backend no responde en http://localhost:8000`

Backend no está corriendo. Ver pre-requisito 2.

### `❌ Frontend no responde en http://localhost:4200`

`ng serve` no está corriendo. Ver pre-requisito 3.

### `strict mode violation: getByRole(...) resolved to N elements`

Hay 2+ elementos en la página con el mismo texto accesible (común con copy
duplicado entre nav y CTAs). Usá un locator más estricto como
`page.locator('nav').getByRole(...)` o `page.getByRole('heading', ...)`.

## Referencias

- [spec.md@0.1.0](./../FEATURES/qa-e2e/spec.md) — contrato funcional.
- [plan.md@0.1.0](./../FEATURES/qa-e2e/plan.md) — capas e implementación.
- [tasks.md@0.1.0](./../FEATURES/qa-e2e/tasks.md) — 38 tasks granulares.
- [ADR-002](../../docs/adrs/ADR-002-testing-strategy.md) — pirámide testing.
- [ADR-003](../../docs/adrs/ADR-003-test-resolver-security.md) — test resolver pluggable.
