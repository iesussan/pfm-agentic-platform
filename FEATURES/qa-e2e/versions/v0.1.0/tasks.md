---
feature: qa-e2e
artifact: tasks
version: 0.1.0
status: implemented
depends_on:
  - spec@0.1.0
  - plan@0.1.0
  - auth-oauth@>=0.1.2
  - adr-003
---

# Tasks — `qa-e2e@0.1.0`

Tareas accionables derivadas de `plan@0.1.0 §4`. Estados permitidos: `todo | in_progress | done | blocked | skipped`. Cada task referencia uno o más criterios de aceptación (AC-N) de `spec@0.1.0 §6` y/o decisiones (D-N) y/o hallazgos (H-N.M).

## Capa 1 — Test Auth Resolver y Cleanup Backend

**Objetivo**: habilitar autenticación controlada para pruebas E2E sin depender de Google/Microsoft OAuth real, usando un resolver exclusivo de test, protegido por guardrails de entorno, configuración explícita y verificación automatizada.

Esta capa **no desactiva la autenticación productiva**. Agrega una ruta de autenticación test-only para Playwright, disponible únicamente bajo configuración E2E.

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| T1.1 | **Migration 008 / `provider='test'`** — Confirmar `alembic current` → `008 (head)`; si no, ejecutar `alembic upgrade head` | H1.1, auth-oauth@0.1.2 | done | Output `alembic current` capturado |
| T1.2 | **Test Auth Resolver** — Crear `backend/src/framework/auth/test_resolver.py` con: (a) cache process-local `_test_user_cache: dict[str, str]`; (b) función `_upsert_test_user(sub, email, name)` con SQL raw + `provider='test'`; (c) `async def resolve_test_user(request) -> CurrentUser` que decodifica JWT alg=none y resuelve `user_id`; (d) banner ASCII log al primer request | D2, D4, D6, D12, AC-2 | done | Archivo creado; T1.7 8/8 pass; banner visible en `evidencias/banner.log` |
| T1.3 | **Guard runtime anti-prod** — Agregar al `test_resolver.py` el guard import-time `if get_settings().app.environment == "prod": raise RuntimeError("test_resolver loaded in prod — refusing")`. Verifica que el módulo NUNCA se carga en producción | ADR-003 L3, AC-6 | done | `test_guard_raises_when_prod_env` pass + smoke manual en `evidencias/guard-prod.log` |
| T1.4 | **Config `playwright.toml`** — Crear `config/playwright.toml` (copia de `local.toml`) con `[app].environment = "local"` y `[auth].resolver = "framework.auth.test_resolver:resolve_test_user"`. NO modificar `local.toml` ni `sample.toml` | AC-3, AC-4 | done | Archivo nuevo creado; boot manual T1.9 verde |
| T1.5 | **Endpoint `POST /pdfs/_test/cleanup`** — Agregar a `backend/src/app/pdfs/routes.py` con guard runtime: si `get_settings().auth.resolver != "framework.auth.test_resolver:resolve_test_user"` → `raise HTTPException(404)`. Invoca `hard_delete_all_by_user` (T1.6) + limpia blobs | AC-14, AC-15 | done | Endpoint con `include_in_schema=False`; T1.8 2/2 pass |
| T1.6 | **`hard_delete_all_by_user`** — Agregar método al `PdfsRepo` en `backend/src/app/pdfs/repository.py`. Setea GUC `app.current_user_id` antes del DELETE para respetar RLS. NO expuesto vía endpoint productivo | AC-14 | done | Método agregado; retorna lista de `blob_path`; T1.8 lo ejercita |
| T1.7 | **Tests unitarios del resolver / guard** — Crear `backend/tests/unit/auth/test_test_resolver.py` con 4 tests TDD: `test_guard_raises_when_prod_env` (T1.3), `test_decode_jwt_alg_none_returns_claims`, `test_cache_hit_skips_db`, `test_upsert_uses_provider_test_literal` | plan §5, ADR-002 TDD | done | `pytest ...test_test_resolver.py` → **8/8 pass** (4 obligatorios + 4 sanity) |
| T1.8 | **Tests integración cleanup** — Crear `backend/tests/integration/test_pdfs_cleanup.py` con 2 tests: `test_cleanup_returns_404_with_oauth_resolver` (config local), `test_cleanup_hard_deletes_pdfs_with_test_resolver` (config playwright + upload 2 PDFs vía API + POST cleanup + GET vacío + row count en DB = 0) | plan §5 | done | `pytest ...test_pdfs_cleanup.py` → **2/2 pass** |
| T1.9 | **Smoke boot manual** — Boot del backend con `MILUCA_CONFIG_PATH=config/playwright.toml`: verificar (a) banner `⚠️ TEST AUTH RESOLVER ACTIVE ⚠️` al primer request; (b) `/health/readiness` → 200; (c) cambiar temporalmente `[app].environment = "prod"` → backend aborta con `RuntimeError` | AC-5, AC-6 | done | `evidencias/banner.log` + `evidencias/guard-prod.log` |

## Capa 2 — Playwright infra mínima

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| T2.1 | `npm install --save-dev @playwright/test` en `frontend/` y `npx playwright install chromium` | AC-1, D1, D10 | done | `package.json` con devDep nuevo + browser descargado |
| T2.2 | Crear `frontend/e2e/playwright.config.ts` (Chromium, baseURL `http://localhost:4200`, `workers: 1`, globalSetup, globalTeardown, timeout 30s) | AC-1, riesgo §6 (workers=1) | done | `npx playwright test --list` retorna sin error |
| T2.3 | Crear `frontend/e2e/fixtures/users.ts` con UUIDs reservados `userA: 11111111-…` y `userB: 22222222-…` | D5, spec §3.6 | done | archivo creado |
| T2.4 | Crear `frontend/e2e/fixtures/pdfs/Enero2026.PDF.pdf` (copy de `examples/visa/`, no symlink) | D8, spec §3.3 | done | `git diff` muestra archivo binario nuevo |
| T2.5 | Crear `frontend/e2e/fixtures/factories.ts` con generadores `makeNonPdf()`, `makeInvalidMagicPdf()`, `makeLargePdf(sizeMb)` | AC-1 | done | archivo creado |
| T2.6 | Crear `frontend/e2e/helpers/auth.ts` con `loginAs(page, userId, options?)` que (a) construye JWT alg=none con 3 partes; (b) persiste en localStorage; (c) navega a `/app`; (d) espera shell montado | D6, AC-7 | done | helper exportado + spec smoke (T2.9) lo usa OK |
| T2.7 | Crear `frontend/e2e/helpers/pdfs-api.ts` con `uploadPdfViaApi`, `listPdfsViaApi`, `deletePdfsForUser` (mismo bearer fake) | D11 | done | helpers exportados |
| T2.8 | Crear `frontend/e2e/global-setup.ts` con 4 healthchecks (Postgres+Azurite vía backend `/health/readiness`, frontend `/`, `auth-mode` via test endpoint o probing, cleanup de userA+userB vía endpoint `_test/cleanup`) | AC-8, AC-9 | done | `npx playwright test` corre globalSetup sin error |
| T2.9 | Crear `frontend/e2e/global-teardown.ts` que repite el cleanup de userA+userB | AC-9 | done | tras run, tabla `pdfs` no contiene filas de test users |
| T2.10 | Crear spec smoke `frontend/e2e/specs/gestion-pdfs/smoke.spec.ts` con un único test `loginAs(userA) + page.goto('/app') + expect dashboard visible`. Se elimina o promueve a `ui-hub` en Capa 3 | AC-7, AC-12 | done | `npx playwright test smoke.spec.ts` → 1/1 pass |
| T2.11 | Agregar scripts `e2e`, `e2e:ui`, `e2e:install` a `frontend/package.json` | AC-1 | done | `npm run e2e` funciona |

## Capa 3 — 9 specs con ≥20 escenarios

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| T3.1 | `specs/gestion-pdfs/upload.spec.ts` con 4 escenarios: PDF válido drag-drop (AC-2), non-PDF rechazado (AC-3), >10MB rechazado (AC-4), magic bytes inválidos (AC-5) | gestion-pdfs AC 2-5 | done | 4/4 tests pass |
| T3.2 | `specs/gestion-pdfs/dedup.spec.ts` con 2 escenarios: re-upload mismo SHA retorna id existente (AC-6), re-upload tras delete reactiva (AC-7) | gestion-pdfs AC 6-7 | done | 2/2 tests pass |
| T3.3 | `specs/gestion-pdfs/list-rls.spec.ts` con 2 escenarios: userA no ve PDFs de userB (AC-8), userA pide pdf de userB → 404 (AC-9) | gestion-pdfs AC 8-9 | done | 2/2 tests pass; requiere 2 logins en paralelo (browser contexts) |
| T3.4 | `specs/gestion-pdfs/download.spec.ts` con 1 escenario: URL SAS descarga el PDF original con bytes idénticos al fixture (AC-10) | gestion-pdfs AC-10 | done | 1/1 test pass; assert bytes con sha256 match |
| T3.5 | `specs/gestion-pdfs/delete.spec.ts` con 1 escenario: delete oculta el PDF de la lista (AC-11) | gestion-pdfs AC-11 | done | 1/1 test pass |
| T3.6 | `specs/gestion-pdfs/ui-hub.spec.ts` con 3 escenarios: nav 'Mis PDFs' → `/app/pdfs` (AC-12), upload zone muestra progress bar (AC-13), lista renderea cards con campos esperados (AC-14) | gestion-pdfs AC 12-14 | done | 3/3 tests pass |
| T3.7 | `specs/gestion-pdfs/events.spec.ts` con 1 escenario: upload en `/app/pdfs` actualiza dashboard `/app` sin reload (AC-15) | gestion-pdfs AC-15 | done | 1/1 test pass; assert sin `page.reload()` intermedio |
| T3.8 | `specs/gestion-pdfs/dashboard-dual-state.spec.ts` con 3 escenarios: Estado A (sin PDFs muestra "Sube tu primer PDF"), Estado B (1 PDF muestra resumen), transición A→B→A (upload + delete único) (AC-18) | gestion-pdfs AC-18 | done | 3/3 tests pass |
| T3.9 | `specs/gestion-pdfs/metadata-display.spec.ts` con 5 escenarios: título = "Enero 2026" (AC-21, D15), "Pagas hasta: 23 feb 2026" visible (AC-22, D16), bcp-logo.svg sin fetch externo (AC-23, D17), "Ciclo 26 dic 2025 - 25 ene 2026" (AC-24, D18), valores DB exactos del fixture vía API (AC-19, D13) | gestion-pdfs AC 19-24 | done | 5/5 tests pass; usa `page.route` para asertar zero fetch a wikimedia |
| T3.10 | Eliminar o promover `smoke.spec.ts` de Capa 2 (T2.10) para no duplicar coverage | — | done | grep no encuentra `smoke.spec.ts` o lo encuentra como referencia documentada |

## Capa 4 — Cierre y verificación

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| T4.1 | Crear `frontend/e2e/README.md` con: 4 pre-requisitos, comandos `npm run e2e`, cómo agregar nuevos specs, cómo correr con `--grep`, cómo abrir UI mode | AC-13 (del spec qa-e2e §6: README) | done | archivo creado |
| T4.2 | Run completo: `npx playwright test` debe terminar verde y `< 3 min` en Mac M-series. Ajustar timeouts/optimizar si excede | AC-10, AC-11 | done | output con tiempo total guardado en `evidencias/qa-e2e/run.txt` |
| T4.3 | Capturar evidencias en `FEATURES/qa-e2e/evidencias/`: (a) `banner.log` con banner backend, (b) `playwright-ui.png` screenshot del UI mode, (c) `test-list.txt` output de `--list`, (d) `run.txt` output de la corrida completa con tiempos | DoD §14.1, AC-12 | done | 4 archivos en `evidencias/` |
| T4.4 | Actualizar `feature.yaml`: `status: implemented` al completar T1-T3, luego `status: verified` cuando todas las evidencias estén capturadas | DoD §14.1 | done | `feature.yaml` con `status: verified` |
| T4.5 | Actualizar `CHANGELOG.md` con entry `## [0.1.0] - 2026-05-10` siguiendo Keep a Changelog: Added (resolver, config, endpoint, suite), Security (mitigaciones D13), Operational findings (H1.1), Evidence (paths a evidencias) | §15 metodología | done | entry visible |
| T4.6 | Crear `versions/v0.1.0/` snapshot inmutable con: `feature.yaml`, `spec.md`, `plan.md`, `tasks.md`, `CHANGELOG.md`, `manifest.yaml`, y `evidencias/` completa | §13 metodología | done | directorio inmutable con `manifest.yaml` |
| T4.7 | Marcar `feature.yaml.status: released` y `last_updated: YYYY-MM-DD` | §14.1, §18 paso 19 | done | frontmatter final |
| T4.8 | Update SQL todos: `qa-e2e-impl` → done | session DB | done | SELECT muestra estado final |

## Resumen

- **Total tasks**: 38 (T1.1-T1.9, T2.1-T2.11, T3.1-T3.10, T4.1-T4.8).
- **Total escenarios Playwright**: 22 (4+2+2+1+1+3+1+3+5 = 22) → cumple `≥20` de AC-1.
- **Criterios de aceptación spec qa-e2e cubiertos**: 15/15 (AC-1 a AC-15).
- **Criterios gestion-pdfs cubiertos vía E2E**: 20/25 (resto en capas inferiores per §3.5 de spec).
- **Tests TDD requeridos antes de cerrar**: 4 unit (T1.7) + 2 integration (T1.8) + 22 Playwright = **28 tests verdes** condición de DoD.

## Criterios para mover el feature de `implemented` → `verified`

Per §14.1 metodología y plan §5, los siguientes hechos deben observarse antes de marcar `verified`:

- ✅ Todas las tasks T1.x, T2.x, T3.x, T4.1-T4.3 en estado `done`.
- ✅ `pytest backend/tests/` → ≥84 tests passing (82 existing + 4 T1.7 + 2 T1.8 nuevos = al menos 88; ajustar si hay overlap).
- ✅ `npx playwright test` → 22/22 verdes en `< 3 min`.
- ✅ Banner backend visible y guard de prod abortando comprobado.
- ✅ Endpoint `_test/cleanup` → 404 cuando resolver no es test.
- ✅ Evidencias capturadas en `FEATURES/qa-e2e/evidencias/`.
- ✅ Mitigaciones D13 §4.1 (5 ítems) verificadas como vigentes.
