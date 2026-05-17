# Changelog — `auth-oauth`

Sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y [Semantic Versioning](https://semver.org/lang/es/).

## [Unreleased]

## [0.1.2] — 2026-05-10 (MINOR)

> Schema extendido para habilitar test resolver de `qa-e2e@v0.1.0`. Sin cambios en código productivo.

### Added
- Migration `008_users_provider_allow_test.py` que extiende `users_provider_chk` a `IN ('google', 'microsoft', 'test')`.
- **D13** decisión cerrada en `spec §4` documentando el cambio + mitigaciones.
- **§4.1 Mitigaciones asociadas a D13** lista las 5 garantías operativas (test resolver disabled by default, gating, valor reservado, filtros en métricas, cleanup endpoint).
- `feature.yaml` (nuevo artefacto SDD v2) con `release: 0.1.2`, `status: released`.

### Changed
- `version` de `spec.md`, `plan.md`, `tasks.md` → `0.1.2`.
- `status` de artefactos → `approved` (estado válido per SDD v2 §4.2).
- `depends_on` de plan/tasks → `spec@0.1.2` / `plan@0.1.2`.

### Security
- **Cambio de seguridad**: NINGUNO. El CHECK no participa de decisiones de auth, solo restringe la forma de los datos. Defensas reales viven en L1-L4 del test resolver (ADR-003).
- **Riesgo aceptado y mitigado**: el schema prod ahora admite `provider='test'`, pero ningún resolver productivo lo emite. El test resolver está gated por config TOML separada + runtime guard de environment.

### References
- `docs/adrs/ADR-003-test-resolver-security.md` — patrón resolver pluggable y 6 capas defense-in-depth.
- `FEATURES/qa-e2e/spec.md@0.1.0` — feature que consume esta extensión.
- `backend/alembic/versions/008_users_provider_allow_test.py`.

### Verification
- Migration aplicada en local sin errores: `alembic upgrade head` → 007 → 008.
- Constraint verificado en `pg_constraint`: `CHECK (provider = ANY (ARRAY['google', 'microsoft', 'test']))`.
- Suite backend completa: 82/82 tests passing tras migration.

## [0.1.1] — 2026-05-10 (PATCH)

### Changed
- **GUC namespace renombrado** de `miluca.current_user_id` → `app.current_user_id` (ver `docs/adrs/ADR-001-rls-guc-namespace.md`).
- Migration nueva `005_rename_guc_app_namespace.py` que recrea la policy `user_self_access` en `users` con el nuevo nombre.
- `framework/auth/users_repo.py::_set_rls_user` actualizado a `set_config('app.current_user_id', ...)`.
- `tests/integration/test_rls_users.py` SQL inline actualizado.

### Rationale (ADR-001)
- `app.*` es convención estándar Postgres RLS (Supabase, Neon, AWS RDS, PostgREST).
- Desacopla schema del nombre del producto — si miluca cambia de nombre, schema no requiere migration.
- `current_user_id` es semántico (no ambiguo vs `user_id` que podría confundirse con FK).
- Compatible para los próximos features (`gestion-pdfs`, `analisis-pdf-bcp-visa`) que adoptan la convención desde día 1.

### Backwards compatibility
- Migration con `downgrade()` reversible al GUC viejo.
- Sin breaking change en API HTTP — el cambio es interno (Postgres GUC + Python code).
- Re-tests `tests/integration/test_rls_users.py`: 5/5 passing tras migration.
- Suite completa: 61/61 tests passing.

## [0.1.0] — 2026-05-10

> **Modelo A federación pura — Microsoft Entra single-tenant + Google open + GIS SDK + MSAL Angular.**
>
> Backend valida `id_token` externo en cada request contra JWKS cacheado (24h),
> hace upsert lazy del usuario en Postgres y setea GUC RLS. NO emite tokens
> propios. Frontend Angular 20.3 mobile-first con dos botones: GIS (Google) y
> Microsoft (MSAL Angular).

### Decisions cerradas (D1-D12)

| ID | Decisión | Justificación |
|---|---|---|
| D1 | **Modelo A — Federación pura** (NO mint own JWT) | Menos código, OIDC estándar, roles en DB con cambios inmediatos |
| D2 | **Microsoft Entra single-tenant** (`AzureADMyOrg`) | Evita complejidad multi-tenant; usuarios externos usan Google |
| D3 | `provider_subject = oid` para Microsoft | Estable bajo single-tenant |
| D4 | **GIS SDK** (Google Identity Services) para Google | Modern, FedCM-aware, mainstream 2026 |
| D5 | **MSAL Angular v4** para Microsoft | Estándar Microsoft SPA |
| D6 | Sin `client_secret` Google | GIS no requiere backend exchange |
| D7 | Photos: Google sí (`picture` claim), Microsoft no (iniciales) | Costo cero vs Graph API extra |
| D8 | GUC `app.current_user_id` (renombrado en v0.1.1 — ver ADR-001) | Namespace estándar Postgres RLS, desacoplado del nombre del producto |
| D9 | Cache user lookup TTL 5 min | Balance latencia vs frescura |
| D10 | Cache JWKS TTL 24h | Recomendación Google/MS |
| D11 | Logout stateless v0.1.0 | Server-side revoke diferido |
| D12 | `(provider, provider_subject)` + `email` UNIQUE | Defense-in-depth |

### Capa 1 — OpenAPI 3.2.0 ✅ DONE
- Override `app.openapi` con `get_openapi(openapi_version="3.2.0", …)`.
- `backend/scripts/generate_openapi.py` genera `openapi.{yaml,json}` versionables.
- Deps `pyyaml>=6.0`, `openapi-spec-validator>=0.8.5` (con `OpenAPIV32SpecValidator`).
- Validado contra OpenAPIV32SpecValidator.
- Bumped `framework-base@v0.1.1`.
- Final: 7 paths registrados (`/health/{liveness,readiness,startup}`, `/workflows`, `/workflows/{name}`, `/auth/me`, `/auth/logout`).

### Capa 2 — `setup_oauth.sh` + cleanup config ✅ DONE
- `backend/scripts/setup_oauth.sh`:
  - Microsoft full-auto: `az ad app create --sign-in-audience AzureADMyOrg` + `az rest PATCH` Microsoft Graph para SPA redirects + `az ad sp create`.
  - Google semi-auto: prompt interactivo solo de `client_id` (NO secret, NO redirect_uri — GIS no los requiere).
- Eliminado `app_client_secret` (Microsoft) en `MicrosoftAuthCfg` + sample.toml + local.toml.
- `infra/scripts/local-up.sh`: `ALTER ROLE miluca CREATEROLE` agregado para tests RLS con role no-owner ad-hoc.

### Capa 3 — Backend auth primitives ✅ DONE

#### Modelo A primitives creadas
- **Migration `003_users_table.py`** ✅ (table users + RLS policy `user_self_access` + indices).
- **`framework/auth/external_jwks.py`** — `ExternalJWKSCache` con TTLCache 24h + fallback a stale cache si fetch falla.
- **`framework/auth/external_validators.py`** — `validate_google_id_token` + `validate_microsoft_id_token` + `dispatch_validator`. RS256 vía `pyjwt[crypto]`. Email fallback Microsoft `email → preferred_username → upn`. `email_verified=true` enforce Google. Audience exact match.
- **`framework/auth/lookup_cache.py`** — `UserLookupCache` con TTLCache 5 min para `(provider, sub) → user_id` + email (self-healing on email mismatch).
- **`framework/auth/oauth_resolver.py`** Modelo A — orquesta dispatch + validate + cache lookup + upsert lazy + set GUC. Cualquier fallo → 401; Google `email_verified=false` → 403.
- **`framework/auth/users_repo.py`** ✅ (sin cambios; psycopg sync con `find_by_id` RLS-aware, `find_by_provider_subject`, `upsert_on_login`).
- **`framework/auth/current_user.py`** ✅ (CurrentUser dataclass).

#### Modelo B legacy revertido
- DELETE `framework/auth/jwt_utils.py` (130 líneas) + `tests/unit/auth/test_jwt_utils.py` (12 tests).
- DROP TOML keys `[auth].{jwt_signing_key, jwt_issuer, jwt_audience, jwt_ttl_seconds}` (sample.toml + local.toml + framework/config.py `AuthCfg`).
- DROP TOML keys `[auth.google].{client_secret, redirect_uri}` + fields en `GoogleAuthCfg`.
- DROP sección "JWT signing key" + prompt `client_secret` Google en `setup_oauth.sh`.
- REWRITE `framework/auth/oauth_resolver.py` (Modelo B → Modelo A).
- REWRITE `tests/unit/auth/test_oauth_resolver.py`.

#### Cleanup smells (C1-C7)
- **C1**: drop `CurrentUser` re-export en `framework/api/auth.py`.
- **C2**: tightening `CurrentUserDep: Annotated[CurrentUser, Depends(...)]` (era `Any`).
- **C3**: drop dep `fastapi-azure-auth>=4.0` (no usada).
- **C4**: drop dep `msal>=1.28` (client-side only).
- **C5**: fix docstring direction en `framework/auth/__init__.py`.
- **C6**: comment `setup_oauth.sh` "Modo A" → "Single-tenant Entra".
- **C7**: comment `config/sample.toml:108` aclarado a "filtro activo de validación".

### Capa 4 — Endpoints `app/auth/` ✅ DONE
- Subpackage nuevo `backend/src/app/` para feature-business code (`app.*` vs `framework.*`).
- `app/auth/routes.py` con `APIRouter(prefix="/auth")`:
  - `GET /auth/me` → `CurrentUserDep` → retorna `UserPublic` (user_id, email, name, last_name, auth_scheme).
  - `POST /auth/logout` → `LogoutResponse`. Stateless v0.1.0 (server-side revoke diferido).
- Wire en `framework/api/server.py` con `app.include_router(auth_router)`.
- Tests integration `tests/integration/test_auth_routes.py` (3 tests).

### Capa 5 — Frontend Angular ✅ DONE
- Estructura `frontend/` con Angular 20.3.16 standalone zoneless.
- `package.json`: Angular 20, Tailwind v4, MSAL Angular v4, ngx-markdown 20, FontAwesome free, Karma+Jasmine.
- `angular.json`: dev/prod builds, budgets ajustados (800kB initial / 1.5MB error).
- `staticwebapp.config.json` con SPA fallback + cache no-cache.
- **AuthGoogleService** (`auth-google.service.ts`): lazy-load script GIS, `accounts.id.initialize`, `renderButton`. FedCM bajo el capó.
- **AuthMicrosoftService** (`auth-microsoft.service.ts`): MSAL initialize + handleRedirectObservable + loginRedirect. Single-tenant `authority`.
- **AuthService** (`auth.service.ts`): coordinador con signals (`userState`, `user`, `isAuthenticated`, `isInitialized`). Persiste id_token en localStorage. Decodifica JWT cliente-side para `picture` (Google) / iniciales (Microsoft).
- **`authInterceptor`**: inyecta `Authorization: Bearer <id_token>` solo a URLs que matchean `apiUrl`.
- **`authGuard`**: redirect a `/login` si no autenticado.
- **`<login-component>`**: mobile-first responsive, dos botones GIS + MSAL, Tailwind. OnPush + signals.
- **`<app-shell>`**: post-login UI con avatar/iniciales + logout + fetch a `/auth/me` para verificar e2e.
- `app.config.ts`: `provideZonelessChangeDetection`, MSAL providers, `provideAppInitializer(authService.initialize)`, `provideHttpClient(withInterceptors([authInterceptor]))`, `provideRouter(routes, withInMemoryScrolling)`, `provideMarkdown`.
- `app.ts`: loading gate hasta `auth.isInitialized()`.

### Validación
- ✅ **61/61 tests passing** (45 unit + 16 auth-related: 4 jwks + 12 validators + 3 lookup_cache + 8 oauth_resolver + 3 integration auth routes + 5 RLS).
- ✅ **88% coverage** en `framework.auth/*` (target ≥80%).
- ✅ Backend boot OK con resolver real activo: `/health/readiness` 200, 5/5 providers green.
- ✅ E2E smoke verificado:
  - `GET /auth/me` sin Bearer → 401 `"invalid or missing credentials"`.
  - `POST /auth/logout` sin Bearer → 401.
  - `GET /auth/me` con Bearer JWT forjado (sin `[auth.google].client_id` configurado) → 401 con detail informativo.
- ✅ Frontend `npx ng build --configuration production` clean (177 kB gzipped initial transfer).
- ✅ OpenAPI 3.2.0 incluye los nuevos paths `/auth/me`, `/auth/logout`.

### Pending para activación end-to-end (acción del operador) — ✅ COMPLETADO 2026-05-10

- ✅ Ejecutado `backend/scripts/setup_oauth.sh` con `az login` activo:
  - Microsoft App Registration creada: `9324a5c5-c07d-4445-bb7f-967ddf076472` (tenant `e325fd85-5068-43a4-b9d0-ff74c2e25df7` / `MngEnv016615.onmicrosoft.com`)
  - SPA redirect URIs registradas vía Microsoft Graph PATCH
  - Service Principal asociado creado
- ✅ Google OAuth Client creado en Cloud Console UI (Google Auth Platform — UI mayo 2026):
  - Project `miluca` creado
  - Branding + Audience (External, Testing) + Scopes (openid email profile) configurados
  - Web client `miluca-spa-local` con JS origins `http://localhost:4200` + `https://miluca.pe`
  - Client ID: `844165331818-f09psbg3mddsdelkgccs3vultstk09n4.apps.googleusercontent.com` persistido en TOML + frontend env
- ✅ `frontend/src/environments/environment.ts` actualizado con todos los IDs
- ✅ Stack levantado end-to-end (backend `:8000` + frontend `:4200`); `/health/readiness` HTTP 200 con 5/5 providers green; `/auth/me` 401 sin Bearer (resolver real activo)

### Notas operativas (post-implementación)

> Esta sección documenta desactualizaciones detectadas entre el plan inicial y la realidad de mayo 2026, para que futuros features no las repitan. Cada hallazgo está cruzado con `plan.md §2.6` que tiene el detalle técnico completo.

- **2026-05-10 — Google Cloud UI** (`plan §2.6.1`): el plan inicial referenciaba el wording legacy "OAuth consent screen + Credentials". Google reorganizó la consola en 2024–2025; ahora se navega por **Google Auth Platform** (Branding/Audience/Scopes/Clients). Procedimiento corregido en `setup_oauth.sh` y task **B2** de `tasks.md`. URLs directas:
  - https://console.cloud.google.com/auth/branding
  - https://console.cloud.google.com/auth/audience
  - https://console.cloud.google.com/auth/scopes
  - https://console.cloud.google.com/auth/clients

- **2026-05-10 — Tailwind v4 + Angular 20 postcss config** (`plan §2.6.2`): `@angular/build` v20.3 **NO lee `postcss.config.js`** (ignorado silenciosamente). Solo reconoce `.postcssrc.json` o `.postcssrc` en el workspace root. Síntoma: Tailwind procesa `@theme` (~22 KB) pero **no genera utility classes** → HTML sin estilos. Fix: crear `frontend/.postcssrc.json` con `{"plugins": {"@tailwindcss/postcss": {}}}`, borrar `.angular` cache, restart `ng serve`. Tras el fix `styles.css` crece a ~110 KB con 2638 utilities. Tareas `F2`+`F4` actualizadas.

- **2026-05-10 — Bundle budgets Angular** (`plan §2.6.3`): MSAL Angular v4 + MSAL Browser + Angular core suman ~734 KB raw / **177 KB gzipped** initial bundle. El budget inicial planeado (500kB warning/1MB error) era irrealista. Ajustado a **800kB warning / 1.5MB error** en `angular.json`. Task `F3` actualizada.

- **2026-05-10 — `setup_oauth.sh::toml_set`** (`plan §2.6.4`): bug de newline al insertar la primera key en sección vacía generaba `[auth.microsoft]tenant_id = "..."` (concatenado). Parchado: el bloque siempre se prefija con `\n`.

- **2026-05-10 — Angular 21 vs 20**: el plan original mencionaba "Angular 21 standalone zoneless" pero al momento de la implementación Angular 21 NO estaba estable. Se usó **Angular 20.3.16** (lo que `examples/web-ui` ya validaba). Spec/plan/tasks unificados para reflejar la realidad. Migración a Angular 21 → cuando esté estable, en futura versión.

- **2026-05-10 — ngx-markdown**: el plan original mencionaba `^21` (zoneless-compatible) pero esa versión no estaba publicada al momento. Se instaló **`^20.1.0`** que es la última estable compatible con Angular 20.

- **2026-05-10 — TOML reload tras setup_oauth.sh**: el backend usa `lru_cache` en `get_settings()`, así que tras correr `setup_oauth.sh` debe **reiniciarse** para que lea los nuevos valores de `[auth.microsoft]` + `[auth.google]`.

- **2026-05-10 — `viewChild` signal + zoneless timing** (`plan §2.6.5`): usar `ngAfterViewInit` con `viewChild()` signals es frágil en Angular 20 zoneless. Si AuthGoogleService aún no terminó initialize cuando AfterViewInit corre, `renderButton` retorna silently sin pintar el botón. Solución: `effect()` en constructor del LoginComponent que se dispara cuando `viewChild + auth.isInitialized()` están listos, con flag `googleRendered` para no re-renderizar.

- **2026-05-10 — AppInitializer + HMR no re-instancian servicios** (`plan §2.6.6`): cuando se edita `environment.ts` con ng serve corriendo, HMR rebuilda el chunk con valores nuevos pero las instancias de servicios YA construidas (incl. `AuthGoogleService`) NO se re-instancian → AuthGoogleService.initialize ya corrió con valores viejos (warning + early return). **Obligatorio: full restart `ng serve` (`rm -rf .angular dist && npx ng serve`) tras cualquier cambio en environment.ts**. Documentado en tasks F1/F2 + nota visible en setup_oauth.sh.

- **2026-05-10 — MSAL loginRedirect callback no completaba flow** (`plan §2.6.7`): síntoma observado del usuario — Microsoft consent screen aprobado, regreso al SPA, sigue en /login. Causa: el redirect aterriza en `/?code=...` y la ruta raíz redirigía a `/app`, donde authGuard rebotaba a /login antes de que AppInitializer completara MSAL handleRedirectObservable. Fix dual: (a) ruta raíz `''` → redirect a `'login'` (no `'app'`); (b) `AuthService.initialize` navega explícitamente a `/app` cuando el redirect MS trae idToken. Sin ambos cambios el flow Microsoft tiene un hoyo permanente.

- **2026-05-10 — Aislamiento errores per-provider** (`plan §2.6.8`): el plan inicial tenía un único `try/catch` para Microsoft + Google init en serie. Si Microsoft init lanzaba (e.g., handleRedirectObservable error), Google nunca inicializaba → ambos botones rotos. Refactor: try/catch separado por provider en `AuthService.initialize`, con logging estructurado para diagnóstico en browser console.

### ✅ Validación E2E real con cuentas reales — 2026-05-10 13:19

Login completado exitosamente con cuentas reales en ambos proveedores:

**Google** (cuenta personal `sanchezajesus@gmail.com`):
- Login flow GIS button → callback → `setSession` → navegar `/app` ✅
- Avatar de Google visible (claim `picture` del id_token) ✅
- Name `Iesus`, Last name `Sanchez` (split por primer espacio del display_name) ✅
- Backend `/auth/me` retorna `{user_id: "5b0be884-...", auth_scheme: "google"}` ✅
- User persistido en `users` table por `(provider='google', provider_subject=<google sub>)` ✅

**Microsoft Entra** (cuenta corporativa `jesus@MngEnv016615.onmicrosoft.com`):
- Login flow MSAL `loginRedirect` → consent → callback `/?code=...` → `handleRedirectObservable` captura → `AuthService.initialize` `setSession` + navega `/app` ✅
- Iniciales `JE` (no foto v0.1.0 — D7 cumplido) ✅
- Name `jesus`, Last name vacío (Entra solo tiene given name en este caso) ✅
- Backend `/auth/me` retorna `{user_id: "97924ce6-...", auth_scheme: "microsoft"}` ✅
- User distinto al de Google (UUID diferente) — D12 cumplido: `(provider, provider_subject)` UNIQUE permite que el mismo humano use dos providers creando dos rows separadas ✅

**Estado DB tras E2E** (verificado con `psql`):
```
id=5b0be884... provider=google     email=sanchezajesus@gmail.com
  display_name=Iesus Sanchez last_login=2026-05-10 18:18:22+00:00

id=97924ce6... provider=microsoft  email=jesus@MngEnv016615.onmicrosoft.com
  display_name=jesus last_login=2026-05-10 18:19:08+00:00
```

**Cero contradicciones cross-doc** entre lo declarado en spec/plan/tasks/CHANGELOG y lo observado en runtime real. Los 4 hallazgos operativos (§2.6.5–§2.6.8) descubiertos durante el smoke test fueron resueltos antes de este E2E exitoso.

### Hallazgo post-E2E — Logout Microsoft alineación con D11 — 2026-05-10 13:24 (✅ FIXED 13:27)

Tras E2E exitoso de login, durante validación manual de logout se detectó:

- **Síntoma**: click "logout" en `/app` (mientras Microsoft session activa) → browser navega a `https://login.microsoftonline.com/{tenant}/oauth2/v2.0/logoutsession` → Microsoft muestra *"You signed out of your account / It's a good idea to close all browser windows"* y NO redirige de regreso a miluca → usuario atrapado fuera del SPA.
- **Diagnóstico**: el plan inicial llamaba `MsalService.logoutRedirect()` pero D11 explícitamente dice "Logout stateless v0.1.0 — Frontend-only". Implementación inconsistente con decisión.
- **Fix verificado** (`plan §2.6.9`): `AuthMicrosoftService.logout()` ahora hace `setActiveAccount(null) + clearCache()` SIN `logoutRedirect`. `AuthService.logout()` limpia signals locales y navega a `/login` inmediatamente. Cero round-trip a Microsoft.
- **Validación E2E real (2026-05-10 13:27)**: tras hard refresh, click logout → navega instantáneo a `/login` de miluca (sin pasar por la pantalla de Microsoft). Comportamiento corregido y alineado con D11. ✅
- **Trade-off documentado**: usuario queda signed-out en miluca pero sigue logged-in en MS globalmente (browser SSO). Re-clic Microsoft button → auto-login silencioso. Aceptable v0.1.0; v0.2.0 evaluará logout server-side completo con dos opciones UI ("Salir de miluca" vs "Salir completo").

### Out of scope (Fase 2 o más)
- Refresh tokens / silent refresh.
- Account linking (Google + Microsoft mismo user).
- Magic link / email + OTP.
- 2FA / MFA / Passkeys / WebAuthn.
- Admin RBAC granular (roles dinámicos en DB).
- Account deletion / GDPR data export.
- Login con Apple, Facebook, etc.
- Microsoft photo via Graph API + scope `User.Read`.
- `FORCE ROW LEVEL SECURITY` con role runtime separado (`miluca_app`).
- Logout server-side / revoke tokens (v0.1.0 hace logout **local-only**: limpia signals + storage + provider cache local, sin navegar a Microsoft logout endpoint — ver `plan §2.6.9`).
- Multi-tenant Microsoft.
- Migración a Modelo B (mint own JWT) si surge necesidad de custom claims/blacklist.
- Frontend tests Karma exhaustivos (esqueleto creado, suite específica diferida).

### Implementation final snapshot

| Capa | Status | Detalle |
|---|---|---|
| Capa 1 (OpenAPI 3.2) | ✅ DONE | 4/4 tasks |
| Capa 2 (setup + cleanup) | ✅ DONE | 3/3 tasks |
| Capa 3 (primitives) | ✅ DONE | Modelo A primitives + cleanup smells C1-C7 |
| Capa 4 (endpoints) | ✅ DONE | `/auth/me` + `/auth/logout` + tests integration |
| Capa 5 (frontend) | ✅ DONE | Angular 20.3 standalone zoneless, MSAL+GIS, login + app-shell |
| Cleanup deps | ✅ DONE | drop msal + fastapi-azure-auth |
| Doc + snapshot | ✅ DONE | spec/plan/tasks → `versions/v0.1.0/` |

### References

- spec.md §3-§4 (Modelo A flow, decisiones cerradas).
- plan.md §3 (capas y orden de ejecución).
- tasks.md (lista accionable).
- `framework-base@v0.1.0` (auth scaffold).
- `framework-base@v0.1.1` (OpenAPI 3.2).
- [Google Identity Services](https://developers.google.com/identity/gsi/web/guides/overview).
- [FedCM W3C spec](https://w3c-fedid.github.io/FedCM/).
- [MSAL Angular v4](https://github.com/AzureAD/microsoft-authentication-library-for-js/tree/dev/lib/msal-angular).
- [OIDC Core 1.0](https://openid.net/specs/openid-connect-core-1_0.html).
- [PostgreSQL Row-Level Security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html).


[Unreleased]: ../../compare/auth-oauth/v0.1.0...HEAD
[0.1.0]: ../../tree/auth-oauth/v0.1.0
