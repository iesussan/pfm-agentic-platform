---
feature: auth-oauth
artifact: plan
version: 0.1.0
status: implemented
depends_on:
  - spec@0.1.0
  - framework-base@>=0.1.1
---

# Plan de implementación — `auth-oauth@0.1.0`

## 1. Enfoque general

Pivotar Capa 3 desde Modelo B (mint own JWT, parcialmente implementado) a **Modelo A (federación pura)**. Eliminar código de signing/JWT propio que ya no aplica, agregar primitivas de validación OIDC externa (JWKS cache, validators per-provider, dispatcher), y luego construir Capa 4 (endpoints `/auth/me`, `/auth/logout`) y Capa 5 (frontend).

Todo en local-first; deploy a Azure se difiere hasta cerrar `infra-base@v0.2.0`.

## 2. Decisiones técnicas

### 2.1 Backend Modelo A — flujo por request

```
1. Frontend envía Authorization: Bearer <id_token>  (de Google o Microsoft)
2. resolver oauth_resolver.resolve_oauth_user(request):
   a. Extrae token del header.
   b. Decodifica el header del JWT sin verificar firma → lee `iss` claim.
   c. Dispatcher:
        - iss matchea Google → validate_google_id_token(token)
        - iss matchea Microsoft single-tenant → validate_microsoft_id_token(token)
        - else → 401
   d. Validator:
        - Fetch JWKS desde cache (TTL 24h); fallback a remote si miss.
        - Verifica firma RS256 con kid del header.
        - Verifica claims: iss, aud, exp, email_verified (Google).
        - Retorna ProviderClaims tipado.
   e. Lookup user con cache (provider, subject) → user_id (TTL 5 min):
        - Cache hit + email del cache == email del token: skip DB.
        - Cache miss o email mismatch: users_repo.upsert_on_login(...) → invalida cache → set fresh.
   f. Setea SET LOCAL miluca.current_user_id = '<user_id>' en la sesión Postgres del request.
   g. Retorna CurrentUser.
3. Endpoints downstream usan CurrentUserDep (typed Annotated[CurrentUser, ...]).
```

### 2.2 Frontend stack

| Componente | Lib | Versión instalada | Notas |
|---|---|---|---|
| Framework | `@angular/*` | `^20.3.16` | Standalone zoneless (Angular 21 no estaba estable cuando se implementó; alineado con `examples/web-ui`) |
| Login Google | GIS SDK JS | `https://accounts.google.com/gsi/client` (script tag, lazy load) | No es lib npm; FedCM-aware en browsers compatibles |
| Login Microsoft | MSAL Angular | `@azure/msal-angular@^4` + `@azure/msal-browser@^4` | Single-tenant `authority` |
| CSS framework | Tailwind v4 | `tailwindcss@^4.1.17` + `@tailwindcss/postcss@^4.1.17` | **Config: `.postcssrc.json` (NO `postcss.config.js`)** — ver §2.6 |
| Typography plugin | `@tailwindcss/typography` | `^0.5.19` | Para markdown rendering futuro |
| Markdown render | `ngx-markdown` | `^20.1.0` | (`^21` no estable al momento de la implementación) |
| Iconos | `@fortawesome/fontawesome-free` | `^7.1.0` | Importado vía `all.min.css` |

GIS no es lib npm sino script tag dinámico cargado lazy. AuthService inicializa con `accounts.id.initialize({client_id, callback})`. MSAL se inicializa vía `provideAppInitializer`.

### 2.3 Backend dependencies — estado final

```toml
# Mantener:
"pyjwt[crypto]>=2.8",      # JWT decode + RS256 verify para id_tokens externos
"httpx==0.28.1",            # JWKS fetch
"cachetools>=5.3",          # TTLCache JWKS + user lookup
"psycopg[binary]>=3.1",     # users repo

# Drop (cleanup):
# "fastapi-azure-auth>=4.0"  # ← no se usa, drop
# "msal>=1.28"                # ← lib client-side; backend NO la necesita en Modelo A
```

### 2.4 Esquema final tabla `users`

Definitivo en spec §3.2. Migration `003_users_table.py` ya creada y validada (en Capa 3 Modelo B se aplicó; sigue válida tal cual).

### 2.5 TOML — estado final esperado

Sección `[auth]`:
```toml
[auth]
resolver = "framework.auth.oauth_resolver:resolve_oauth_user"
# NO jwt_* keys (Modelo A no emite tokens propios)
```

Sección `[auth.google]`:
```toml
[auth.google]
client_id = "<...>.apps.googleusercontent.com"   # filtro de audience
scopes    = "openid email profile"                # GIS scopes
# NO client_secret (GIS no requiere)
# NO redirect_uri  (GIS callback es JS, no redirect HTTP)
```

Sección `[auth.microsoft]`:
```toml
[auth.microsoft]
tenant_id     = "<uuid>"
app_client_id = "<uuid>"
scopes        = "openid email profile"   # MSAL scopes
```

### 2.6 Hallazgos operativos durante la implementación

Se documentan aquí desactualizaciones detectadas entre lo previsto inicialmente y la realidad de mayo 2026, para que futuros features no las repitan.

#### 2.6.1 Google Cloud Console UI — "Google Auth Platform" (mayo 2026)

Lo que el plan inicial documentaba como **"OAuth consent screen + Credentials"** ya no aplica. Google reorganizó la consola en 2024–2025:

| Antes (legacy) | Ahora (mayo 2026) | URL |
|---|---|---|
| OAuth consent screen | **Google Auth Platform → Branding** | https://console.cloud.google.com/auth/branding |
| Test users | **Google Auth Platform → Audience** | https://console.cloud.google.com/auth/audience |
| Scopes | **Google Auth Platform → Data Access** | https://console.cloud.google.com/auth/scopes |
| Credentials → OAuth client ID | **Google Auth Platform → Clients** | https://console.cloud.google.com/auth/clients |

Procedimiento actualizado en `backend/scripts/setup_oauth.sh` y en `tasks.md` task **B2**.

#### 2.6.2 Angular 20 + Tailwind v4 — `.postcssrc.json` no `postcss.config.js`

Angular `@angular/build` (20.3.x) **solo lee `.postcssrc.json` o `.postcssrc`** del workspace root. El convencional `postcss.config.js` es **silenciosamente ignorado** por el bundler.

Síntoma del bug: Tailwind v4 procesa el `@theme` (genera ~22 KB de variables) pero **no genera ninguna utility class** en el CSS final → el HTML se ve como texto plano sin estilos.

Diagnóstico:
- `curl http://localhost:4200/styles.css | wc -c` → ~22 KB (solo @theme).
- `grep "\.bg-slate-50" styles.css` → 0 matches.

Solución verificada:
1. Eliminar `postcss.config.js`.
2. Crear `.postcssrc.json` en `frontend/`:
   ```json
   { "plugins": { "@tailwindcss/postcss": {} } }
   ```
3. Borrar caché Angular (`rm -rf .angular dist`) y `ng serve` de nuevo.

Tras el fix: `styles.css` crece a ~110 KB con 2638 utility classes generadas. Mismo patrón usado en `examples/web-ui`.

#### 2.6.3 Bundle budget Angular ajustado para MSAL

El plan inicial proponía `500kB warning / 1MB error` (initial bundle). Con MSAL Angular v4 + MSAL Browser + Tailwind core + Angular Router + FontAwesome, el bundle production llega a **734 KB raw / 177 KB gzipped**, excediendo el 500kB warning original. Ajustado a **`800kB warning / 1.5MB error`** en `angular.json` — realista y alineado con la transferencia gzipped que es lo que importa para perf real.

#### 2.6.4 `setup_oauth.sh::toml_set` — bug newline tras header

El helper `toml_set()` perdía el newline tras un header de sección al insertar la primera key en una sección recién vaciada (e.g. `[auth.microsoft]tenant_id = "..."`). Parchado: el código ahora asegura que el bloque siempre comience con `\n` antes de concatenar la nueva línea.

#### 2.6.5 `viewChild` signal + zoneless + lifecycle timing

El plan inicial usaba `ngAfterViewInit` para llamar `auth.renderGoogleButton(host)` con `host = this.googleBtnHost()?.nativeElement`. **En Angular 20 zoneless, esto es frágil** porque:

- El `viewChild()` signal puede no estar consistentemente disponible en `ngAfterViewInit` antes de la primera detección de cambios.
- Si AuthGoogleService aún no terminó `initialize()` (script GIS aún cargando), `renderButton` retorna silently sin pintar nada.
- Resultado visible: el botón Google nunca aparece, sin error en consola.

Solución verificada: usar `effect()` reactivo en el constructor del componente que se dispara cuando AMBOS estén listos:

```typescript
effect(() => {
  const host = this.googleBtnHost()?.nativeElement;
  const ready = this.auth.isInitialized();
  if (!host || !ready || this.googleRendered() || !this.googleEnabled()) {
    return;
  }
  this.auth.renderGoogleButton(host);
  this.googleRendered.set(true);
});
```

`AuthService.isInitialized` es un signal que se setea a `true` después de que `provideAppInitializer` termina. El `effect` es self-gating con `googleRendered` para evitar render múltiple.

#### 2.6.6 AppInitializer + HMR — bundle válido pero servicios con estado viejo

`provideAppInitializer(authService.initialize)` corre **una sola vez** al boot. Cuando se edita `environment.ts` con ng serve corriendo:

- HMR rebuilda el chunk con los nuevos valores ✅.
- El browser carga el chunk nuevo via HMR.
- **Pero las instancias de servicios YA construidas no se re-instancian** — `AuthGoogleService.initialize()` ya corrió con valores viejos (e.g., `googleClientId === ''` warning + early return).

Resultado: bundle correcto + UI sin botón Google.

Solución obligatoria: **full restart de `ng serve` (no HMR)** después de cambios en `environment.ts`. Se documenta en task `F1`/`F2` y se debería automatizar en CI con `npm run start` (que limpia `.angular/` antes).

#### 2.6.7 MSAL `loginRedirect` callback no completa el flujo

Síntoma observado: usuario click "Continuar con Microsoft", llega a consent screen, aprueba, regresa al SPA, **pero nada visible cambia** (sigue en /login).

Causa raíz: cuando MSAL completa el redirect, el browser aterriza en `http://localhost:4200/?code=...` (path raíz). El plan inicial tenía:

```typescript
{ path: '', pathMatch: 'full', redirectTo: 'app' },
```

Race condition:
1. URL `/?code=...&state=...` carga.
2. main.js boot → `provideAppInitializer(authService.initialize)` empieza a correr (async).
3. **EN PARALELO**: Angular Router activa la ruta `''` → redirect a `/app`.
4. `authGuard` evalúa `auth.isAuthenticated()` → false (aún no setSession) → redirect a `/login`.
5. AppInitializer eventualmente termina, MSAL captó el token, pero el usuario ya está en `/login` y nadie lo notifica de navegar a /app.

Solución verificada (dos cambios complementarios):

1. **Cambiar root redirect a `/login`**:
   ```typescript
   { path: '', pathMatch: 'full', redirectTo: 'login' },
   ```

2. **AuthService.initialize navega explícitamente a /app cuando el redirect Microsoft trae token**:
   ```typescript
   if (msAccount?.idToken) {
     this.setSession(msAccount.idToken, 'microsoft');
     this.router.navigateByUrl('/app');
   }
   ```

Sin (1) y (2), hay un agujero permanente en el flujo Microsoft. Documentado en task `F13`.

#### 2.6.8 Aislamiento de errores per-provider

El plan inicial tenía un solo `try/catch` envolviendo `microsoft.initialize()` y `google.initialize()` en serie. Si Microsoft fallaba (e.g., handleRedirectObservable lanzaba), Google nunca inicializaba → ambos botones quedaban rotos.

Solución verificada: **try/catch separado por proveedor**, fallo en uno no afecta al otro. AuthService.initialize ahora aísla cada init en su propio bloque + logging estructurado para diagnóstico browser console.

#### 2.6.9 Logout Microsoft — local-only en v0.1.0 (alinear con D11)

Síntoma observado: tras click "Logout", el usuario era redirigido a `login.microsoftonline.com/{tenant}/oauth2/v2.0/logoutsession` y veía la pantalla *"You signed out of your account — It's a good idea to close all browser windows"*. Microsoft no redirigía de vuelta a miluca, dejando al usuario fuera del SPA.

Causa raíz: el plan inicial llamaba `MsalService.logoutRedirect()`, que navega al endpoint de Microsoft logout. Para que Microsoft redirija de vuelta, `postLogoutRedirectUri` debe estar **explícitamente registrado en el App Registration** como redirect URI (no solo en MSAL config). Aunque `setup_oauth.sh` registra `http://localhost:4200` como SPA redirect URI, eso aplica a login redirects; para post-logout en algunos casos requiere registro adicional vía `web.logoutUrl` o `spa.redirectUris` con flag específico.

**Pero más importante**: este comportamiento **contradice la decisión D11** ("Logout stateless v0.1.0 — Frontend-only; revocación server-side en v0.2.0"). El plan inicial debía implementar logout local-only desde el principio.

Solución verificada (alinea con D11):

1. `AuthMicrosoftService.logout()` → llama `instance.setActiveAccount(null)` + `instance.clearCache()` SIN `logoutRedirect`.
2. `AuthService.logout()` → clears local session signals + storage; trigger `clearCache` en background (no await); navega a `/login` inmediatamente.

Trade-off documentado: el usuario queda signed-out en miluca pero sigue logged-in globalmente en el provider (browser SSO). Re-clic en "Continuar con Microsoft" hace auto-login silencioso porque MSAL detecta cuenta cacheada en cookies de Entra. **Esto es aceptable para v0.1.0** — un usuario que quiere logout total puede cerrar el browser o limpiar cookies manualmente.

v0.2.0 evaluará:
- Server-side revoke vía `/auth/logout` que invalide en blacklist.
- `postLogoutRedirectUri` correctamente registrado para flow Microsoft full logout opcional.
- UI con dos opciones: "Salir de miluca" (local) vs "Salir completo" (incluye provider).

### 2.7 Smells a limpiar

| ID | Smell | Acción |
|---|---|---|
| C1 | `framework/api/auth.py` re-exporta `CurrentUser` sin consumidores | Eliminar re-export |
| C2 | `CurrentUserDep = Annotated[Any, ...]` | Tightening a `Annotated[CurrentUser, ...]` |
| C3 | `fastapi-azure-auth` dep no importada | Drop |
| C4 | `msal` dep no importada (backend) | Drop |
| C5 | Docstring de `framework/auth/__init__.py` con dirección de re-export invertida | Corregir |
| C6 | Comment `setup_oauth.sh` usa label interno "Modo A" | Rephrase a "Single-tenant Entra" |
| C7 | Comment `config/sample.toml:108` ambigüo | Aclarar "filtro activo de validación" |

## 3. Capas / orden de ejecución

### Capa 1 — OpenAPI 3.2.0 baseline ✅ DONE
- Override `app.openapi` con `get_openapi(openapi_version="3.2.0", ...)` siguiendo patrón oficial FastAPI.
- Script `backend/scripts/generate_openapi.py` genera `openapi.{yaml,json}`.
- Validado con `openapi-spec-validator` (OpenAPIV32SpecValidator).
- Bumped `framework-base@v0.1.1`.

### Capa 2 — setup_oauth.sh + cleanup config ✅ DONE
- `setup_oauth.sh` end-to-end:
  - Microsoft: `az ad app create --sign-in-audience AzureADMyOrg` + `az rest PATCH` para SPA redirects + `az ad sp create`.
  - Google: prompt interactivo (URL Cloud Console + paste `client_id`).
- Eliminado `app_client_secret` de `MicrosoftAuthCfg` + sample.toml + local.toml.

### Capa 3 — Backend auth primitives 🟡 IN PROGRESS

#### 3.1 Pivot Modelo B → Modelo A (revert + rebuild)

**Eliminar (Modelo B legacy):**
1. DELETE `backend/src/framework/auth/jwt_utils.py`
2. DELETE `backend/tests/unit/auth/test_jwt_utils.py`
3. DROP TOML keys `[auth].jwt_signing_key`, `jwt_issuer`, `jwt_audience`, `jwt_ttl_seconds` en `config/sample.toml` y `config/local.toml`
4. DROP fields correspondientes en `framework/config.py` `AuthCfg` (Python, no TOML)
5. DROP TOML keys `[auth.google].client_secret`, `[auth.google].redirect_uri` en sample.toml + local.toml
6. DROP fields `client_secret`, `redirect_uri` en `framework/config.py` `GoogleAuthCfg`
7. DROP sección "JWT signing key" en `setup_oauth.sh` (~25 líneas)
8. DROP prompt `client_secret` Google en `setup_oauth.sh`
9. DROP exports jwt items en `framework/auth/__init__.py`
10. **REWRITE** `backend/src/framework/auth/oauth_resolver.py` (el archivo permanece, su contenido se reemplaza por implementación Modelo A — cubierto en §"Crear" item 4)
11. **REWRITE** `backend/tests/unit/auth/test_oauth_resolver.py` (idem, contenido nuevo)

**Crear (Modelo A primitives):**
1. `framework/auth/external_jwks.py` — `ExternalJWKSCache` con TTLCache(maxsize=8, ttl=86400). Métodos: `get_keys(jwks_uri)`. Fallback a cache stale si fetch falla.
2. `framework/auth/external_validators.py` — `validate_google_id_token`, `validate_microsoft_id_token(tenant_id)`, `dispatch_validator(token)`. Cada validator retorna `ProviderClaims` (subject, email, name, picture, provider). 401 en cualquier fallo.
3. `framework/auth/lookup_cache.py` — `UserLookupCache` con TTLCache(maxsize=1024, ttl=300). Methods: `get(provider, subject)`, `set(...)`, `invalidate(...)`.
4. `framework/auth/oauth_resolver.py` (contenido nuevo Modelo A) — orquesta dispatch + validate + cache + upsert + set GUC.
5. Tests:
    - `tests/unit/auth/test_external_jwks.py` (4 tests)
    - `tests/unit/auth/test_external_validators.py` (10 tests, mocking httpx + JWKS)
    - `tests/unit/auth/test_oauth_resolver.py` (contenido nuevo, 8 tests)
    - `tests/unit/auth/test_lookup_cache.py` (3 tests)

**Sin cambios:**
- Migration `003_users_table.py` ✅
- `framework/auth/users_repo.py` ✅
- `framework/auth/current_user.py` ✅
- `framework/api/auth.py` (resolve_dev_user) ✅
- Tests `tests/integration/test_rls_users.py` (5 tests) ✅
- `infra/scripts/local-up.sh` (CREATEROLE) ✅

#### 3.2 Cleanup smells (en paralelo a 3.1)

C1 + C2 + C3 + C4 + C5 + C6 + C7 según tabla §2.7.

### Capa 4 — Endpoints `app/auth/`

```
backend/src/app/
├── __init__.py
└── auth/
    ├── __init__.py
    └── routes.py         # APIRouter con /auth/me, /auth/logout
```

- `GET /auth/me` → `CurrentUserDep` → retorna user.
- `POST /auth/logout` → 200, mensaje informativo.
- Wire `app.include_router(auth_router.router)` en `framework/api/server.py`.
- Tests integration: ~3 tests (200 con bearer, 401 sin bearer, logout 200).

### Capa 5 — Frontend Angular

#### 5.1 Estructura

```
frontend/src/app/
├── services/
│   ├── auth.service.ts                  # signals; coordina GIS + MSAL
│   ├── auth-google.service.ts           # GIS SDK lifecycle
│   ├── auth-microsoft.service.ts        # MSAL lifecycle
│   ├── auth.interceptor.ts              # Bearer injection
│   └── ...
├── guards/
│   └── auth.guard.ts
├── components/
│   ├── login-component/
│   │   ├── login-component.{ts,html,css}
│   │   └── ...
│   └── user-profile/
│       └── user-profile.{ts,html,css}
└── ...
```

#### 5.2 Flow Google (GIS)
1. Component `<login-component>` renderiza Google sign-in button via `accounts.id.renderButton`.
2. GIS callback recibe credential (id_token).
3. `AuthService.handleGoogleCredential(idToken)`: guarda en localStorage (`auth.token` + `auth.provider='google'`).
4. Navigate a `/app`.

#### 5.3 Flow Microsoft (MSAL)
1. Component `<login-component>` botón "Continuar con Microsoft" → `MsalService.loginRedirect`.
2. `provideAppInitializer(authService.initialize)`: corre `MsalService.handleRedirectPromise()` al boot.
3. Si hay account: tomar `account.idToken`, guardarlo (`auth.token` + `auth.provider='microsoft'`).
4. Navigate a `/app`.

#### 5.4 authInterceptor
- Si URL matchea `apiUrl`: inyecta `Authorization: Bearer ${authService.getToken()}` (id_token activo).

#### 5.5 authGuard
- Si `auth.token` ausente o expirado (decoded `exp` < now) → `redirect /login`.

#### 5.6 photo
- Google: `picture` claim del id_token (decoded en frontend).
- Microsoft: iniciales (`name[0:2].toUpperCase()`).

## 4. Testing strategy

| Layer | Tools | Coverage target |
|---|---|---|
| Backend unit (`framework/auth/*`) | pytest + httpx mock + cachetools | ≥ 80% |
| Backend integration (`tests/integration/`) | pytest + Postgres real (CREATEROLE habilitado por local-up.sh) | RLS validado, upsert idempotent |
| E2E manual smoke | curl + cuenta Google real + cuenta Microsoft del tenant | criteria 11+12 spec §5 |
| Frontend (Capa 5) | Karma + Jasmine | AuthService (mocked GIS/MSAL) + login-component render |

## 5. Risks/mitigations (ver spec §6)

## 6. Referencias
- spec.md §3-§4 (modelo A, decisiones cerradas)
- `examples/aks-agent` framework patterns (resolver, dependencies)
- `examples/web-ui` (MSAL Angular reference, Tailwind v4)
- GIS docs (https://developers.google.com/identity/gsi/web)
