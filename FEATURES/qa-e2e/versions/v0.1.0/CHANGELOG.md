# Changelog — `qa-e2e`

Sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y [Semantic Versioning](https://semver.org/lang/es/).

## [Unreleased]

## [0.1.0] — 2026-05-10

> Suite Playwright E2E para `gestion-pdfs@v0.1.0`. Cubre 20 de 25 criterios vía 22 escenarios en 9 archivos spec. Test resolver pluggable activado por `config/playwright.toml` con 4 capas defense-in-depth activas (ADR-003).

### Added

- **Backend test resolver** (`backend/src/framework/auth/test_resolver.py`): ruta de autenticación test-only que decodifica JWT alg=none sin validar firma. SQL raw para `INSERT users` con `provider='test'`. Cache process-local.
- **Config dedicada** `config/playwright.toml` que apunta `[auth].resolver` al test resolver. `local.toml` y `sample.toml` intocados.
- **Endpoint test-only** `POST /pdfs/_test/cleanup` con guard runtime (404 si resolver no es test). `include_in_schema=False`.
- **Método `hard_delete_all_by_user`** en `PdfsRepo` (no expuesto vía API productiva).
- **Migration 008** (`auth-oauth@0.1.2`) que extiende `users_provider_chk` a `{google, microsoft, test}`. Ver D13 spec auth-oauth@0.1.2.
- **ADR-003** documentando el patrón test resolver pluggable + 6 capas defense-in-depth (L1-L4 activas, L5-L6 deuda).
- **Suite Playwright** en `frontend/e2e/`:
  - `playwright.config.ts` (Chromium, workers=1, traces on failure).
  - `global-setup.ts` + `global-teardown.ts` con 4 healthchecks + cleanup userA/B.
  - Fixtures: `users.ts` (UUIDs reservados), `factories.ts` (PDFs sintéticos), `pdfs/Enero2026.PDF.pdf` (copy del fixture canónico).
  - Helpers: `auth.ts` (`loginAs` con JWT alg=none 3-partes), `pdfs-api.ts` (HTTP wrappers).
  - **22 escenarios** distribuidos en 9 archivos: `upload`, `dedup`, `list-rls`, `download`, `delete`, `ui-hub`, `events`, `dashboard-dual-state`, `metadata-display`.
- **README** `frontend/e2e/README.md` con pre-requisitos, comandos, patrones y troubleshooting.
- **Scripts npm**: `e2e`, `e2e:ui`, `e2e:install`.

### Security

- **Defense-in-depth ADR-003** (6 capas):
  - L1: bypass code en archivo separado (auditable).
  - L2: config TOML explícita (`local.toml`/`sample.toml` apuntan al resolver real).
  - L3: import-time guard `RuntimeError` si `environment == "prod"`.
  - L4: banner ASCII al primer request.
  - L5: CI gate (**deuda** v0.2.0 — no hay CI todavía).
  - L6: Docker multi-stage (**deuda** v0.2.0 — no hay deploy productivo).
- **Mitigaciones D13 (`auth-oauth@0.1.2`)**:
  - Test resolver disabled by default.
  - `provider='test'` documentado como interno/reservado.
  - Métricas de usuarios reales filtran `provider IN ('google', 'microsoft')`.
  - Cleanup endpoint elimina test-owned data safely.

### Decisions (D1-D12)

| ID | Decisión |
|---|---|
| D1 | Playwright sobre Cypress / WebDriver |
| D2 | Test resolver pluggable vía config TOML (ver ADR-003) |
| D3 | Scope v0.1.0 = 20 criterios E2E (resto en capas inferiores) |
| D4 | Test resolver usa SQL raw (no `users_repo.upsert_on_login`) |
| D5 | `provider='test'` en filas de test users |
| D6 | JWT estructuralmente válido en `loginAs` (alg=none, 3 partes) |
| D7 | Sin `data-testid` en v0.1.0 (selectores semánticos) |
| D8 | Fixtures con `fs.copyFileSync` (no symlink) |
| D9 | CI deferred a v0.2.0 |
| D10 | Solo Chromium en v0.1.0 |
| D11 | Cleanup vía `global-setup` + endpoint test-only |
| D12 | Cache process-local en test resolver |

### Operational findings

- **H1.1** — CHECK constraint `users_provider_chk` rechazaba `provider='test'`. Resuelto vía `auth-oauth@v0.1.2` migration 008 (extiende a `{google, microsoft, test}`). Ver `plan §2.6.6` (gestion-pdfs) y `plan §7 H1.1` (qa-e2e).

### Evidence

Verificación final ejecutada el 2026-05-10:

| Métrica | Valor |
|---|---|
| Backend tests | **92/92 pass** (`pytest tests/`) |
| Playwright tests | **22/22 pass** (`npm run e2e`) |
| Total runtime suite Playwright | **8.5s** (target <3 min) |
| Specs descubiertos | 22 tests in 9 files (`--list`) |
| Banner backend visible | Sí, al primer request |
| Guard de prod aborta | Sí, `RuntimeError("test_resolver loaded in prod")` |
| Endpoint cleanup gated | Sí, 404 con `oauth_resolver` activo |

Archivos en `evidencias/`:

- `banner.log` — banner ⚠️ visible al primer request al test resolver.
- `guard-prod.log` — verificación del RuntimeError con environment=prod.
- `capa2-smoke.log` — smoke run de Capa 2 (1/1 pass).
- `run-full.log` — run completo Capa 3 (22/22 pass).
- `test-list.txt` — lista de los 22 escenarios discoverados por Playwright.

### Pre-requisitos

- `framework-base@>=0.1.1`.
- `auth-oauth@>=0.1.2` (migration 008 aplicada).
- `gestion-pdfs@>=0.1.0` (feature target).
- `docs/adrs/ADR-002-testing-strategy.md`.
- `docs/adrs/ADR-003-test-resolver-security.md`.

[Unreleased]: ../../compare/qa-e2e/v0.1.0...HEAD
[0.1.0]: ../../tree/qa-e2e/v0.1.0
