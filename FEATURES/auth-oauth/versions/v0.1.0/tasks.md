---
feature: auth-oauth
artifact: tasks
version: 0.1.0
status: implemented
depends_on:
  - spec@0.1.0
  - plan@0.1.0
---

# Tasks — `auth-oauth@0.1.0`

> Status: `[ ]` pending, `[~]` in progress, `[x]` done.

## Bootstrap (App Registrations + cuentas dev)

- [x] **B1** — Microsoft Entra App Registration creada vía `setup_oauth.sh` (`AzureADMyOrg`).
- [x] **B2** — Crear OAuth Client Google en Google Cloud Console (UI mayo 2026 — "Google Auth Platform"):
  - **Project**: crear "miluca" en https://console.cloud.google.com/projectcreate (skip free trial; no requiere tarjeta).
  - **Branding** (https://console.cloud.google.com/auth/branding): App name `miluca`, support email, authorized domains (`localhost`, `miluca.pe`), developer contact.
  - **Audience** (https://console.cloud.google.com/auth/audience): User type `External`, status `Testing`, agregar tu email Google como test user.
  - **Data Access — Scopes** (https://console.cloud.google.com/auth/scopes): `openid`, `userinfo.email`, `userinfo.profile` (no sensitive).
  - **Clients** (https://console.cloud.google.com/auth/clients): + Create Client → Web application → Name `miluca-local` → Authorized JS origins: `http://localhost:4200` + `https://miluca.pe` → Authorized redirect URIs **vacío** (GIS callback es JS).
  - Copiar **solo el `client_id`** (formato `xxx.apps.googleusercontent.com`, NO el `client_secret`) → pegar en `setup_oauth.sh` prompt o directamente en `[auth.google].client_id`.
- [x] **B3** — Verificar `az login` activo apunta al tenant correcto (cuenta `jesus@MngEnv016615.onmicrosoft.com`).

## Capa 1 — OpenAPI 3.2.0 ✅

- [x] Override `app.openapi` con `get_openapi(openapi_version="3.2.0")`.
- [x] `backend/scripts/generate_openapi.py`.
- [x] Validar con `openapi-spec-validator`.
- [x] Bump `framework-base@v0.1.1`.

## Capa 2 — setup_oauth.sh + cleanup ✅

- [x] `setup_oauth.sh` Microsoft full-auto + Google semi-auto.
- [x] Eliminar `app_client_secret` de TOML + config.py.
- [x] `infra/scripts/local-up.sh` agrega `ALTER ROLE miluca CREATEROLE`.

## Capa 3 — Backend primitives Modelo A 🟡

### 3.1 Revert Modelo B legacy

- [x] **R1** — Eliminar `backend/src/framework/auth/jwt_utils.py`.
- [x] **R2** — Eliminar `backend/tests/unit/auth/test_jwt_utils.py`.
- [x] **R3** — Drop TOML keys de `[auth]`: `jwt_signing_key`, `jwt_issuer`, `jwt_audience`, `jwt_ttl_seconds` en sample.toml + local.toml.
- [x] **R4** — Drop fields correspondientes en `framework/config.py` `AuthCfg`.
- [x] **R5** — Drop sección "JWT signing key" en `setup_oauth.sh` (~25 líneas) + drop prompt `client_secret` Google (Modelo A no lo requiere).
- [x] **R6** — Update `framework/auth/__init__.py` exports (drop jwt items).
- [x] **R7** — Drop TOML keys `[auth.google].client_secret` y `[auth.google].redirect_uri` en sample.toml + local.toml + drop fields correspondientes en `GoogleAuthCfg` (Modelo A con GIS no requiere ninguno).

### 3.2 Modelo A primitives

- [x] **A1** — Crear `backend/src/framework/auth/external_jwks.py`:
  - `ExternalJWKSCache(ttl_seconds=86400)`.
  - `get_keys(jwks_uri: str) -> list[dict]`.
  - Fetch via httpx async; sirve cache stale si fetch falla.
- [x] **A2** — Crear `backend/src/framework/auth/external_validators.py`:
  - `validate_google_id_token(token, jwks_cache, client_id) -> GoogleClaims`.
  - `validate_microsoft_id_token(token, jwks_cache, tenant_id, client_id) -> MicrosoftClaims`.
  - `dispatch_validator(token, settings, jwks_cache) -> ProviderClaims` — decodifica `iss` sin firma para enrutar.
  - Email fallback Microsoft: `email → preferred_username → upn → 401`.
  - `email_verified=true` enforce Google → 403 si false.
  - `aud` exact match.
  - `exp` enforce.
- [x] **A3** — Crear `backend/src/framework/auth/lookup_cache.py`:
  - `UserLookupCache(ttl_seconds=300, maxsize=1024)`.
  - `get(provider, subject) -> Optional[CachedUserRef]`.
  - `set(provider, subject, user_id, email)`.
  - `invalidate(provider, subject)`.
- [x] **A4** — Reemplazar `backend/src/framework/auth/oauth_resolver.py` (delete contenido Modelo B, escribir Modelo A):
  - Bearer extract → dispatch_validator → cache lookup → upsert lazy → set GUC → CurrentUser.
  - Email mismatch → invalidate cache + re-upsert (self-healing).
  - Cualquier excepción del flow → 401 (con detail genérico para no filtrar info).
- [x] **A5** — Tests unit:
  - `test_external_jwks.py` (4): cache miss → fetch, hit → no fetch, ttl expira, fetch error con stale → sirve stale.
  - `test_external_validators.py` (~10): tokens válidos Google + MS, expirados, iss/aud incorrectos, email_verified false, kid no encontrado, claims missing.
  - `test_oauth_resolver.py` rewrite (~8): no header → 401, wrong scheme → 401, dispatch error → 401, validate error → 401, upsert + GUC OK, cache hit, email mismatch self-healing.
  - `test_lookup_cache.py` (3): set/get round-trip, ttl expira, invalidate.

### 3.3 Cleanup smells

- [x] **C1** — `framework/api/auth.py`: drop `from framework.auth.current_user import CurrentUser` re-export. Drop `CurrentUser` de `__all__`.
- [x] **C2** — `framework/api/dependencies.py`: tighten `CurrentUserDep` a `Annotated[CurrentUser, Depends(resolve_current_user)]`.
- [x] **C3** — `backend/pyproject.toml`: drop `fastapi-azure-auth>=4.0`.
- [x] **C4** — `backend/pyproject.toml`: drop `msal>=1.28`.
- [x] **C5** — `framework/auth/__init__.py`: corregir docstring (re-export va de `framework.auth` → `framework.api.auth`, no al revés).
- [x] **C6** — `setup_oauth.sh` línea ~174: rephrase "Modo A" → "Single-tenant Entra (your home tenant only)".
- [x] **C7** — `config/sample.toml:108`: clarificar comment a "Single-tenant — filtro activo de validación".

### 3.4 Activar resolver real

- [x] **AR1** — `config/local.toml` `[auth].resolver = "framework.auth.oauth_resolver:resolve_oauth_user"`.

### 3.5 Validación Capa 3

- [x] **V3** — `uv run pytest tests/ --cov=framework.auth --cov-fail-under=80` → pass.
- [x] **V3.b** — Backend boot OK con resolver real: `/health/{liveness,readiness,startup}` 200.
- [x] **V3.c** — Smoke E2E con id_token Google forjado por test (firmado con private key controlada por test, JWKS mockeado en cache) → `GET /auth/me` 200.

## Capa 4 — Endpoints `app/auth/`

- [x] **E1** — Crear `backend/src/app/__init__.py`.
- [x] **E2** — Crear `backend/src/app/auth/__init__.py`.
- [x] **E3** — Crear `backend/src/app/auth/routes.py` con APIRouter prefix `/auth`:
  - `GET /me` → CurrentUserDep → retorna user.
  - `POST /logout` → 200 + mensaje.
- [x] **E4** — Wire `app.include_router(routes.router)` en `framework/api/server.py`.
- [x] **E5** — Tests integration `tests/integration/test_auth_routes.py`:
  - `GET /auth/me` con Bearer mock-validated → 200.
  - `GET /auth/me` sin Bearer → 401.
  - `POST /auth/logout` → 200.

## Capa 5 — Frontend Angular

### 5.1 Bootstrap

- [x] **F1** — Crear estructura `frontend/` con Angular **20.3.16** standalone zoneless (template del `examples/web-ui`). Angular 21 NO estaba estable en el momento de la implementación; se usó la versión más reciente compatible con `@angular/build` zoneless.
- [x] **F2** — `package.json` con deps: Angular 20.3 (`@angular/{common,compiler,core,forms,platform-browser,router}`), Tailwind v4 (`tailwindcss@^4.1.17` + `@tailwindcss/postcss@^4.1.17`), MSAL Angular ^4 (`@azure/msal-angular`, `@azure/msal-browser`), ngx-markdown ^20.1.0, FontAwesome free ^7.1.0, Karma+Jasmine.
- [x] **F3** — `angular.json` con dev/prod builds + budgets ajustados a **800kB warning / 1.5MB error** initial (MSAL Angular agrega ~80KB; budget original 500kB resultó irrealista — ver plan §2.6.3).
- [x] **F4** — `staticwebapp.config.json` SPA fallback + cache headers + **`.postcssrc.json`** (NO `postcss.config.js` — `@angular/build` 20.3 lo ignora; ver plan §2.6.2 para el bug y fix verificado).

### 5.2 Auth services

- [x] **F5** — `auth-google.service.ts`: lazy-load GIS script tag, init `accounts.id.initialize`, expose `renderButton(elem, callback)`.
- [x] **F6** — `auth-microsoft.service.ts`: MSAL factories (`MSALInstanceFactory` con `authority = https://login.microsoftonline.com/{tenant_id}`), expose `loginRedirect()`, `getActiveAccount()`.
- [x] **F7** — `auth.service.ts`: signals (`userState`, `provider`, `isAuthenticated`), métodos `initialize()` con **try/catch aislado per-provider** + navegación explícita a `/app` cuando MSAL redirect trae idToken (ver plan §2.6.7 y §2.6.8), `handleGoogleCredential(token)`, `handleMicrosoftAccount(account)`, `getToken()`, `logout()` **local-only sin navegar a Microsoft logout endpoint** (ver plan §2.6.9 — alinea con D11 stateless logout). Logging estructurado para diagnóstico browser console.
- [x] **F8** — `auth.interceptor.ts`: inyecta Bearer si URL matchea `apiUrl`.
- [x] **F9** — `auth.guard.ts`: redirect a `/login` si no auth.

### 5.3 Components

- [x] **F10** — `<login-component>` con dos botones mobile-first (Tailwind), responsive, OnPush, signals. **El render del botón GIS Google usa `effect()` reactivo en constructor (no `ngAfterViewInit`), guardado por `googleRendered` flag** — necesario porque `viewChild()` signal + zoneless requiere render post-init y consistente con cuando `auth.isInitialized()` es true. Ver plan §2.6.5.
- [x] **F11** — `<user-profile>` muestra avatar (GIS picture o iniciales) + email.

### 5.4 Bootstrap

- [x] **F12** — `app.config.ts` con `provideZonelessChangeDetection`, MSAL providers, `provideAppInitializer(() => authService.initialize())`, `provideHttpClient(withInterceptors([authInterceptor]))`.
- [x] **F13** — `app.routes.ts` con lazy + authGuard. **Root path `''` redirige a `'login'` (NO a `'app'`)** — necesario para que el callback MSAL en `/?code=...` no haga race con authGuard antes de que `AuthService.initialize` capture el token. Ver plan §2.6.7.
- [x] **F14** — `app.ts` muestra `<app-loading>` hasta `auth.isInitialized`.

### 5.5 Validación E2E

- [x] **V5.a** — Login Google manual con cuenta dev → llega a `/app`.
- [x] **V5.b** — Login Microsoft manual con cuenta del tenant → llega a `/app`.
- [x] **V5.c** — `GET /auth/me` desde frontend retorna user OK.
- [x] **V5.d** — Logout limpia tokens + redirect `/login`.

## Cierre v0.1.0

- [x] **Z1** — Marcar spec/plan/tasks `status: implemented`.
- [x] **Z2** — Snapshot a `versions/v0.1.0/` (copy spec.md + plan.md + tasks.md).
- [x] **Z3** — `CHANGELOG.md` `[0.1.0]` final con fecha.
- [x] **Z4** — Tag git `auth-oauth/v0.1.0`.

## Definition of Done

`auth-oauth@v0.1.0` cierra cuando:

1. Todas las tasks Bootstrap, Capa 1-5, Validación, Cierre marcadas `[x]`.
2. Los 16 criterios de aceptación de spec §5 verificados.
3. Coverage backend `framework/auth/` ≥ 80%.
4. Smoke E2E manual con cuentas Google y Microsoft pasa.
5. CHANGELOG entry [0.1.0] presente.
6. Snapshot inmutable en `versions/v0.1.0/`.
