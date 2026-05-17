---
feature: qa-e2e
artifact: plan
version: 0.1.0
status: implemented
depends_on:
  - spec@0.1.0
  - auth-oauth@>=0.1.2
  - adr-002
  - adr-003
---

# Plan de implementación — `qa-e2e@0.1.0`

## 1. Contexto

`qa-e2e` introduce la suite Playwright como capa BDD/E2E de la pirámide definida en ADR-002. La spec aprobada (`spec.md@0.1.0`) establece:

- Cobertura de 20 de 25 criterios de aceptación de `gestion-pdfs@v0.1.0` mediante 9 archivos spec con ≥20 escenarios.
- Ruta de autenticación test-only vía test resolver pluggable separado (ADR-003), config TOML dedicada y endpoint test-only `_test/cleanup`. NO desactiva auth productiva.
- 6 capas de defense-in-depth (L1-L4 activas en v0.1.0; L5-L6 deuda explícita).
- Solo Chromium, sin CI, sin cross-browser ni mobile.
- Helpers JS para `loginAs` con JWT estructuralmente válido (`alg=none`, 3 partes).
- Fixtures copiadas (no symlinks).

El feature target (`gestion-pdfs@v0.1.0`) ya está cerrado y verificado, lo que provee una base estable contra la cual ejercer la suite.

## 2. Alcance técnico

### 2.1 Componentes nuevos

| Componente | Ubicación | Tipo |
|---|---|---|
| `test_resolver.py` | `backend/src/framework/auth/` | Resolver Python alternativo |
| `config/playwright.toml` | `config/` | Config TOML dedicado |
| Endpoint `POST /pdfs/_test/cleanup` | `backend/src/app/pdfs/routes.py` | FastAPI route con guard runtime |
| `hard_delete_all_by_user` | `backend/src/app/pdfs/repository.py` | Método repo nuevo |
| Suite Playwright completa | `frontend/e2e/` | Tests + helpers + fixtures |
| ADR-003 | `docs/adrs/` | ✅ ya creada |

### 2.2 Componentes intocados

Per criterio §6.14 de la spec: **cero cambios funcionales en `gestion-pdfs`**. Permitido:

- Agregar el endpoint `_test/cleanup` (gated por runtime check).
- Agregar el método `hard_delete_all_by_user` al repo (no expuesto vía endpoint productivo).

NO permitido:

- Modificar `oauth_resolver.py`.
- Modificar `users_repo.py` (`upsert_on_login` mantiene su validación de provider).
- Modificar `config/local.toml` o `config/sample.toml`.
- Cambiar copy / estructura de componentes Angular existentes.

### 2.3 Dependencias externas nuevas

- `@playwright/test >=1.49` (npm devDependency en `frontend/package.json`).
- Browser Chromium descargado vía `playwright install chromium`.

Ninguna dependencia backend nueva.

## 3. Capas o componentes impactados

| Capa | Componentes |
|---|---|
| **Backend / Auth** | `framework/auth/test_resolver.py` (nuevo) |
| **Backend / Config** | `framework/config.py` — sin cambios; `config/playwright.toml` (nuevo) |
| **Backend / PDFs** | `app/pdfs/routes.py` (+endpoint), `app/pdfs/repository.py` (+método) |
| **Frontend / E2E** | `frontend/e2e/*` (estructura completa nueva) |
| **Frontend / package.json** | scripts `e2e`, `e2e:ui`, `e2e:install`; devDependency Playwright |
| **Docs** | `docs/adrs/ADR-003-*` (ya creada) |

Capas NO impactadas: framework-base, gestion-pdfs (lógica), auth-oauth productivo, frontend Angular components, database schema.

## 4. Estrategia de implementación

Cuatro capas secuenciales (declaradas en spec §10):

### Capa 1 — Test Auth Resolver y Cleanup Backend

**Objetivo**: habilitar autenticación controlada para pruebas E2E sin depender de Google/Microsoft OAuth real, usando un resolver exclusivo de test, protegido por guardrails de entorno, configuración explícita y verificación automatizada.

Esta capa **no desactiva la autenticación productiva**. Agrega una ruta de autenticación test-only para Playwright, disponible únicamente bajo configuración E2E.

1. ADR-003 ya creada y `proposed`.
2. **T1.1 Migration 008** — Confirmar `alembic current` → `008 (head)`.
3. **T1.2 Test Auth Resolver** — Crear `framework/auth/test_resolver.py` con cache process-local + función SQL raw `_upsert_test_user` con `provider='test'` + `resolve_test_user` que decodifica JWT alg=none + banner ASCII log al primer request.
4. **T1.3 Guard runtime anti-prod** — Agregar import-time `if settings.app.environment == "prod": raise RuntimeError("test_resolver loaded in prod — refusing")` al test_resolver.
5. **T1.4 Config `playwright.toml`** — Crear `config/playwright.toml` (copia de `local.toml`) con `[app].environment="local"` + `[auth].resolver` apuntando al test resolver. NO tocar `local.toml` ni `sample.toml`.
6. **T1.5 Endpoint `_test/cleanup`** — Agregar `POST /pdfs/_test/cleanup` a `app/pdfs/routes.py` con guard runtime (404 si resolver no es test). Borra blobs + filas vía `hard_delete_all_by_user`.
7. **T1.6 `hard_delete_all_by_user`** — Agregar método al `PdfsRepo` que setea GUC antes del DELETE.
8. **T1.7 Tests unitarios** — 4 tests TDD en `backend/tests/unit/auth/test_test_resolver.py` (guard, decode, cache, upsert).
9. **T1.8 Tests integración cleanup** — 2 tests en `backend/tests/integration/test_pdfs_cleanup.py` (404 con oauth resolver, hard-delete con test resolver).
10. **T1.9 Smoke boot manual** — Boot del backend con `MILUCA_CONFIG_PATH=config/playwright.toml` y verificar banner + healthcheck + RuntimeError al cambiar a `environment="prod"`.

### Capa 2 — Playwright infra mínima

7. `npm install --save-dev @playwright/test` + `npx playwright install chromium`.
8. Crear `frontend/e2e/playwright.config.ts` (Chromium, base URL `http://localhost:4200`, global setup/teardown apuntando a `./global-setup.ts`).
9. Crear `frontend/e2e/global-setup.ts` con 4 healthchecks + cleanup de test users.
10. Crear `frontend/e2e/global-teardown.ts` con cleanup repetido al final.
11. Crear `frontend/e2e/fixtures/users.ts` con UUIDs reservados.
12. Crear `frontend/e2e/fixtures/pdfs/Enero2026.PDF.pdf` (copy de `examples/visa/`).
13. Crear `frontend/e2e/fixtures/factories.ts` (generadores `non-pdf.txt`, `invalid-magic.pdf`, `large-15mb.pdf`).
14. Crear `frontend/e2e/helpers/auth.ts` con `loginAs(page, userId, options?)` (construye JWT alg=none de 3 partes).
15. Crear `frontend/e2e/helpers/pdfs-api.ts` con `uploadPdfViaApi`, `listPdfsViaApi`, `deletePdfsForUser`.
16. Crear un spec smoke (`specs/gestion-pdfs/smoke.spec.ts`) con un único test para validar boot end-to-end.
17. Agregar scripts `e2e`, `e2e:ui`, `e2e:install` a `frontend/package.json`.

### Capa 3 — 9 specs con 20 escenarios

Distribución según spec §3.5:

| Archivo | Escenarios | Criterios cubiertos |
|---|---|---|
| `upload.spec.ts` | 4 | 2, 3, 4, 5 |
| `dedup.spec.ts` | 2 | 6, 7 |
| `list-rls.spec.ts` | 2 | 8, 9 |
| `download.spec.ts` | 1 | 10 |
| `delete.spec.ts` | 1 | 11 |
| `ui-hub.spec.ts` | 3 | 12, 13, 14 |
| `events.spec.ts` | 1 | 15 |
| `dashboard-dual-state.spec.ts` | 3 | 18 (A/B/transición) |
| `metadata-display.spec.ts` | 5 | 19, 21, 22, 23, 24 |

Total: **22 tests** (≥20 requerido por §6.10). El spec smoke de Capa 2 se elimina o se promueve a parte de `ui-hub.spec.ts`.

Cada spec usa `loginAs(page, TEST_USERS.userA)` o `userB` según corresponda. Setup mediante `pdfs-api.ts` cuando hace falta partir con un PDF ya cargado (evita drag-and-drop redundante).

### Capa 4 — README + cierre

18. Crear `frontend/e2e/README.md` con:
    - 4 pre-requisitos.
    - Comandos npm.
    - Cómo agregar nuevos specs.
    - Cómo correr un solo test con `--grep`.
19. Run completo del suite, ajustar timeouts hasta cumplir <3 min (spec §6.11).
20. Capturar `evidencias/qa-e2e/` con: log de banner backend, screenshot de Playwright UI mode, output `npx playwright test --list`, output `npx playwright test` con tiempos.
21. Actualizar `feature.yaml`:
    - `status: implemented` (tras todas las tasks done).
    - `status: verified` (tras evidencias completas).
22. Actualizar `CHANGELOG.md` con entry `[0.1.0] - YYYY-MM-DD` siguiendo Keep a Changelog.
23. Crear snapshot `versions/v0.1.0/` con `feature.yaml`, `spec.md`, `plan.md`, `tasks.md`, `CHANGELOG.md`, `manifest.yaml`, `evidencias/`.
24. `status: released` en feature.yaml.

Orden estricto: Capa 1 antes que Capa 2 (Playwright depende del resolver corriendo). Capa 2 antes que Capa 3 (specs dependen de helpers + fixtures). Capa 4 al final.

## 5. Estrategia de pruebas

| Nivel | Quién prueba | Qué |
|---|---|---|
| **Unit backend** | pytest existente | `test_resolver.py` decode JWT alg=none, guard `RuntimeError` si env=prod, cache hit/miss |
| **Integration backend** | pytest existente + TestClient | Endpoint `/pdfs/_test/cleanup` retorna 404 si resolver no es test, 204 si lo es |
| **E2E (este feature)** | Playwright | 22 escenarios de spec §3.5 |
| **Pre-condiciones** | manual antes de `npm run e2e` | 4 healthchecks de `global-setup.ts` |

**Tests TDD obligatorios para `test_resolver.py`** (ADR-002):

- `test_guard_raises_when_prod_env()` — instancia `Settings` con env=prod, intenta importar el módulo, assert `RuntimeError`.
- `test_decode_jwt_alg_none_returns_claims()` — input JWT estructural conocido, assert claims exactas.
- `test_cache_hit_skips_db()` — mock SQL, llamar dos veces con mismo sub, assert solo 1 ejecución de SQL.
- `test_upsert_uses_provider_test_literal()` — inspeccionar SQL ejecutado, assert que contiene `'test'` como provider.

Estos tests viven en `backend/tests/unit/auth/test_test_resolver.py` (sí, el nombre es divertido).

**Tests integration para el endpoint cleanup**:

- `test_cleanup_returns_404_with_oauth_resolver` — boot con `local.toml`, POST → 404.
- `test_cleanup_hard_deletes_pdfs_with_test_resolver` — boot con `playwright.toml`, upload 2 PDFs vía API, POST cleanup, GET /pdfs retorna lista vacía y row count en DB = 0.

## 6. Riesgos y mitigaciones

Heredados de spec §7, ampliados con análisis técnico:

| Riesgo | Severidad | Mitigación operativa en plan |
|---|---|---|
| Test resolver activado en prod | **Alta** | L3 guard import-time + tests TDD del guard (capa 5). L5/L6 deuda explícita. |
| Cleanup endpoint expuesto en prod | **Alta** | Test integration con `local.toml` valida 404. Sin ese test, no se cierra el feature. |
| Race condition global-setup ↔ tests paralelos | Media | Playwright respeta global-setup como antes-de-todo; configurar `workers: 1` en v0.1.0 para evitar paralelismo de tests (single Postgres, single user shared). v0.2.0 evaluará workers > 1 con users dinámicos. |
| Fragilidad text-match | Media | Decidida en spec D7. Documentar en README qué selectores se rompen al cambiar copy. |
| JWT alg=none rechazado por algún middleware Angular/Playwright | Baja | Validar en Capa 2 con el spec smoke antes de escalar. Si falla, usar `alg: "HS256"` con secret dummy. |
| `provider='test'` rompe constraint check existente en `users` | ~~Media~~ **Resuelto** | Verificado en pre-implementación: el CHECK existe (`CHECK (provider IN ('google','microsoft'))`). Resuelto vía `auth-oauth@v0.1.2` migration 008 que extiende a `{google, microsoft, test}`. Ver §7 H1.1. |
| Containers Apple (Postgres + Azurite) no levantados | Baja | `global-setup.ts` valida con healthchecks y aborta con mensaje accionable. |
| Tiempo total > 3 min | Media | Tag `@slow` para tests que toman > 5s; modo `--grep="@smoke"` para subset rápido. Diferido a v0.2.0 si v0.1.0 cumple. |
| `large-15mb.pdf` generado on-the-fly satura memoria local | Baja | Generar al inicio del test y eliminar al final; usar PDF mínimo válido + padding random. |

## 7. Hallazgos operativos

### H1.1 — CHECK constraint `users_provider_chk` rechaza `provider='test'` (pre-implementación)

- **Síntoma**: la spec D5 establece `provider='test'` para test users, pero la verificación contra Postgres real reveló `CHECK (provider IN ('google', 'microsoft'))` heredada de migration 003 (feature `auth-oauth@v0.1.0`).
- **Causa raíz**: omisión de la spec original de `auth-oauth` que asumía sólo providers OAuth reales. Test resolver no existía como concepto cuando se cerró v0.1.0.
- **Fix verificado**: bump `auth-oauth@v0.1.2` (MINOR) con migration `008_users_provider_allow_test.py` que extiende el CHECK a `{google, microsoft, test}`. Aplicada en local sin errores; 82/82 tests passing post-migration.
- **Evidencia**: `pg_constraint` muestra `CHECK ((provider = ANY (ARRAY['google'::text, 'microsoft'::text, 'test'::text])))` tras `alembic upgrade head`.
- **Impacto en contrato**: MINOR retrocompatible (`auth-oauth`). Sin cambio de contrato externo de `qa-e2e`. Las 5 mitigaciones de spec §4.1 deben cumplirse.

### (futuras entradas durante implementación de Capas 1-4)

## 8. Referencias

- `FEATURES/qa-e2e/spec.md@0.1.0` (fuente de verdad funcional).
- `docs/adrs/ADR-002-testing-strategy.md` (pirámide).
- `docs/adrs/ADR-003-test-resolver-security.md` (patrón resolver pluggable + 6 capas).
- `FEATURES/gestion-pdfs/spec.md@0.1.0 §6` (criterios target).
- `backend/src/framework/auth/oauth_resolver.py` (patrón a paralelizar).
- `backend/src/framework/auth/users_repo.py::upsert_on_login` (motivo del SQL raw en D4).
- `backend/src/framework/config.py::AppCfg.environment` (campo verificado).
- [Playwright docs — global setup](https://playwright.dev/docs/test-global-setup-teardown).
- [Playwright docs — locators](https://playwright.dev/docs/best-practices#use-locators).
