---
feature: auth-oauth
artifact: spec
version: 0.1.2
status: approved
depends_on:
  - infra-base@>=0.1.0
  - framework-base@>=0.1.1
---

# Spec — `auth-oauth@0.1.0`

## 1. Objetivo

Permitir que un usuario inicie sesión en miluca con su cuenta **Google** o **Microsoft Entra (single-tenant del owner del producto)**. El backend valida el `id_token` externo emitido por el proveedor en cada request, persiste/actualiza el perfil del usuario en Postgres, y aplica Row-Level Security a partir del `user_id` interno (UUID).

Es el **primer feature de negocio** ennviable: sin auth no hay multi-usuario, sin multi-usuario no hay PFM personal.

## 2. Capability del negocio

> *"El usuario abre miluca. Hace click en *Continuar con Google* (cualquier cuenta de Google) o *Continuar con Microsoft* (cuentas del tenant Entra del dueño). El frontend obtiene un `id_token` directamente del proveedor (GIS para Google, MSAL Angular para Microsoft) y lo envía al backend como `Authorization: Bearer <id_token>` en cada request. El backend valida la firma RS256 contra el JWKS del proveedor (cacheado 24h), verifica `iss` y `aud`, hace upsert del usuario en `users`, setea la GUC `app.current_user_id` para activar la policy RLS y procesa la request. Logout limpia el storage local del frontend; la invalidación inmediata se difiere a v0.2.0."*

## 3. Alcance

### 3.1 Modelo de auth: federación pura (Modelo A)

No se emite **ningún** token propio del backend. El frontend usa directamente el `id_token` del proveedor. Eso elimina la complejidad de "mint own JWT", signing keys, TTL custom, refresh flow propio.

```
┌──────────────────┐      ┌───────────────────────┐
│  Frontend SPA    │      │      Backend          │
│                  │      │                       │
│  GIS / MSAL      │      │  External JWKS Cache  │
│      ▼           │      │  (Google + Microsoft) │
│  id_token        │      │      ▲                │
│      │           │      │      │  fetch 24h     │
│      ▼           │      │      │                │
│ Bearer <token>   │ ───▶ │  validate RS256       │
│ a cada request   │      │      ▼                │
│                  │      │  lookup users         │
│                  │      │  (cache 5 min)        │
│                  │      │      ▼                │
│                  │      │  set GUC for RLS      │
│                  │      │      ▼                │
│                  │      │  process request      │
└──────────────────┘      └───────────────────────┘
```

**Comparativa explícita** (Modelo A vs B):
- ✅ A: menos código, OIDC estándar, sin signing key.
- ✅ A: roles futuros viven en DB → cambios inmediatos (sin esperar expiry).
- ❌ A: latencia de lookup user en cada request (mitigada con cache 5 min).
- ❌ A: si Google cae, después de 24h cache expira, login Google rompe (Microsoft sigue OK).
- ✅ B (descartado): control de TTL, custom claims en token.
- ❌ B: signing key management, blacklist para logout, más código a mantener.

Modelo A elegido por simplicidad y alineamiento con el principio "no código muerto".

### 3.2 Modelo de datos

```sql
CREATE TABLE users (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email             CITEXT NOT NULL UNIQUE,
    provider          TEXT NOT NULL CHECK (provider IN ('google', 'microsoft', 'test')),
    provider_subject  TEXT NOT NULL,
    display_name      TEXT,
    picture_url       TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at     TIMESTAMPTZ,
    UNIQUE (provider, provider_subject)
);
CREATE INDEX users_provider_subject_idx ON users (provider, provider_subject);
```

**Decisiones de modelado:**

- `id` interno (UUID) como PK. Estable, no cambia si user cambia email. FK target para todas las tablas downstream (`pdfs`, `transactions`, `monthly_analyses`).
- `email` CITEXT (case-insensitive). UNIQUE para evitar dos cuentas accidentales con el mismo email vía providers distintos (ya hay `(provider, provider_subject)` UNIQUE; UNIQUE en email es defense-in-depth y simplifica recuperación / soporte).
- `(provider, provider_subject)` UNIQUE: identidad estable del proveedor.
  - Google: `provider_subject = claims["sub"]` (string numérico, estable).
  - Microsoft (single-tenant): `provider_subject = claims["oid"]` (UUID, estable dentro del tenant).
- **YAGNI**: NO `given_name`, `family_name`, `locale` en v0.1.0 (`display_name` cubre uso actual; agregar columnas en migration futura cuando algún feature las pida).
- **No se persiste el `id_token`**: solo perfil derivado.

### 3.3 Row-Level Security (RLS)

```sql
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
CREATE POLICY user_self_access ON users
  FOR ALL
  USING (id = current_setting('app.current_user_id', true)::uuid)
  WITH CHECK (id = current_setting('app.current_user_id', true)::uuid);
```

- GUC namespace propio: `app.current_user_id` (convención estándar Postgres RLS — ADR-001).
- `current_setting(..., true)` con `missing_ok=true` retorna NULL si no está seteada → policy no matchea → fail-closed.
- **v0.1.0 limitación documentada**: el role runtime `miluca` ES dueño de la tabla → bypass RLS automático. La policy SQL es correcta y validada en tests con `SET LOCAL ROLE miluca_test_app` (rol no-owner). En v0.2.0 se introduce role separado `miluca_app` (sin `BYPASSRLS`) y `FORCE ROW LEVEL SECURITY` para enforcement runtime.
- **Forward-compat**: el resolver y los repos setean `SET LOCAL app.current_user_id = '<user_id>'` en cada transacción **aunque en v0.1.0 sea no-op funcional** (owner bypass). Cuando v0.2.0 introduzca el role no-owner, el mecanismo ya está cableado y RLS empieza a filtrar sin código extra.

### 3.4 Auth backend

Reemplaza el placeholder `framework.api.auth:resolve_dev_user` por el resolver real `framework.auth.oauth_resolver:resolve_oauth_user`:

```python
async def resolve_oauth_user(request: Request) -> CurrentUser:
    token = _extract_bearer(request)            # Authorization: Bearer <id_token>
    claims = dispatch_validator(token)           # decodifica payload → iss → google/microsoft validator
    user = users_repo.upsert_on_login(           # lazy first-login
        provider=claims.provider,
        provider_subject=claims.subject,
        email=claims.email,
        display_name=claims.name,
        picture_url=claims.picture,
    )
    set_rls_guc(user.id)                         # SET LOCAL app.current_user_id
    return CurrentUser(
        user_id=user.id,
        email=user.email,
        name=claims.name,
        last_name="",
        auth_scheme=user.provider,
    )
```

- `dispatch_validator` decodifica el **payload del JWT sin verificar firma** para extraer el claim `iss`. Si `iss == "https://accounts.google.com"` o `"accounts.google.com"` → `validate_google_id_token`. Si matchea regex `^https://login\.microsoftonline\.com/<tenant_id>/v2\.0$` con `tenant_id == settings.auth.microsoft.tenant_id` → `validate_microsoft_id_token`. Else → 401.
- Cache `(provider, provider_subject) → user_id` con TTL 5 min reduce hits a Postgres en sesión activa.
- **Cache invalidation**: si email del token no matchea el de la DB, se invalida la entry del cache y se hace fresh upsert. Self-healing.

### 3.5 Endpoints HTTP

Bajo el prefix `/auth`:

| Método | Path | Auth | Descripción |
|---|---|---|---|
| `GET` | `/auth/me` | Bearer (id_token externo) | Retorna `CurrentUser` del request actual |
| `POST` | `/auth/logout` | Bearer | Stateless: solo retorna 200. Frontend limpia signals + storage + provider local cache (NO redirect al endpoint logout del provider — ver plan §2.6.9). Revocación server-side diferida a v0.2.0 |

**No hay `/auth/google/exchange` ni `/auth/outlook/exchange`** — Modelo A no necesita exchange (frontend obtiene id_token directo del proveedor).

### 3.6 Frontend

Stack:
- **Google Identity Services (GIS)** SDK JS (`https://accounts.google.com/gsi/client`). Renderiza botón nativo, ofrece One-Tap, usa FedCM bajo el capó en browsers compatibles (Chrome 108+).
- **MSAL Angular v4** (`@azure/msal-angular`, `@azure/msal-browser`). Configurado para `authority = https://login.microsoftonline.com/{tenant_id}` (single-tenant).
- **Angular 20.3.16** standalone zoneless (Angular 21 no estaba estable al momento de la implementación; se alineó con `examples/web-ui`).
- **Tailwind CSS v4** (`tailwindcss@^4.1.17` + `@tailwindcss/postcss`). **Importante**: Angular 20's `@angular/build` lee solo `.postcssrc.json` (NO `postcss.config.js`) — ver `plan.md §2.6.2`.
- `AuthService` Angular con signals: maneja ambos flows, expone `userState`, `isAuthenticated`, `getToken$()`.
- `authInterceptor` inyecta `Authorization: Bearer <id_token>` (el del proveedor activo) en todas las llamadas a la API.
- `authGuard` redirige a `/login` cuando no hay token o expiró.
- `<login-component>` mobile-first con dos botones: "Continuar con Google" (botón GIS) + "Continuar con Microsoft" (botón MSAL).

### 3.7 Photos

| Provider | Foto en v0.1.0 | Cómo |
|---|---|---|
| Google | ✅ Sí | `claims["picture"]` del id_token (free) |
| Microsoft | ❌ No (iniciales) | Sin scope `User.Read` adicional, sin Microsoft Graph round-trip. UI muestra `display_name[0:2]` |

Asimétrico aceptado para v0.1.0; en v0.2.0 se evalúa agregar `User.Read` + Graph fetch si UX lo justifica.

### 3.8 Configuración (TOML)

```toml
[auth]
resolver = "framework.auth.oauth_resolver:resolve_oauth_user"
# NO jwt_signing_key, NO jwt_issuer, NO jwt_audience, NO jwt_ttl_seconds
# Modelo A no emite token propio.

[auth.google]
client_id = "<...>.apps.googleusercontent.com"   # filter audience (FILTRO ACTIVO de validación: aud == client_id)
scopes    = "openid email profile"                # frontend GIS scopes
# NO client_secret necesario con GIS SDK (no orquestamos /token exchange)
# NO redirect_uri necesario con GIS (callback en JS dentro del SPA, no redirect HTTP)

[auth.microsoft]
tenant_id     = "<uuid>"   # FILTRO ACTIVO de validación: iss debe contener este tenant_id
app_client_id = "<uuid>"   # FILTRO ACTIVO de validación: aud == app_client_id
scopes        = "openid email profile"   # frontend MSAL scopes
```

`setup_oauth.sh`:
- Crea Microsoft App Registration con `AzureADMyOrg` (single-tenant).
- Configura SPA redirect URIs vía Microsoft Graph (`az rest PATCH`).
- **Google**: usa GIS SDK frontend → solo necesita `client_id`. Usuario crea OAuth 2.0 Client tipo "Web application" en Cloud Console y copia el `client_id` (no `client_secret`, no `redirect_uri`).
- **No genera JWT signing key** (no se usa en Modelo A).

## 4. Decisiones cerradas

| D-id | Decisión | Justificación | Versión |
|---|---|---|---|
| D1 | **Modelo A** (federación pura, sin mint own JWT) | Menos código, OIDC estándar, roles dinámicos vía DB | spec@0.1.0 |
| D2 | **Microsoft single-tenant** (`AzureADMyOrg`) | Evita complejidad multi-tenant; usuarios externos usan Google | spec@0.1.0 |
| D3 | **`provider_subject = oid`** para Microsoft | Estable en single-tenant, no requiere `oid@tid` | spec@0.1.0 |
| D4 | **GIS SDK** para Google | Modern, FedCM-aware, recomendado por Google 2025+ | spec@0.1.0 |
| D5 | **MSAL Angular v4** para Microsoft | Estándar Microsoft para SPAs | spec@0.1.0 |
| D6 | **Sin `client_secret` Google** | GIS no requiere backend exchange | spec@0.1.0 |
| D7 | **Photos Google sí, Microsoft no** | Costo cero vs Graph API call extra | spec@0.1.0 |
| D8 | **GUC `app.current_user_id`** | Convención estándar Postgres RLS (Supabase/Neon/AWS RDS), desacoplada del nombre del producto — ver ADR-001 | spec@0.1.1 |
| D9 | **Cache user lookup TTL 5 min** | Balance latencia DB vs frescura de cambios | spec@0.1.0 |
| D10 | **Cache JWKS TTL 24h** | Recomendación Google/MS, key rotation rate is much lower | spec@0.1.0 |
| D11 | **Logout stateless v0.1.0** | Frontend-only; revocación server-side en v0.2.0 | spec@0.1.0 |
| D12 | **`(provider, provider_subject)` + email UNIQUE** | Defense-in-depth; email como referencia humana | spec@0.1.0 |
| D13 | **`provider` CHECK extendido a `IN ('google', 'microsoft', 'test')`** vía migration 008 | Habilita el test resolver pluggable de `qa-e2e@v0.1.0` (ADR-003). Cambio MINOR retrocompatible al schema. **Seguridad NO depende del CHECK**; defensas reales viven en L1-L4 del test resolver (ADR-003 §Decisión). `'test'` es valor interno/reservado; queries de "usuarios reales" deben filtrar `WHERE provider IN ('google', 'microsoft')`. Ver §3.6 y mitigaciones. | spec@0.1.2 |

## 4.1 Mitigaciones asociadas a D13

Per ADR-003 + decisión del owner del proyecto al aprobar la extensión del CHECK:

- **Test resolver disabled by default**: `config/local.toml`, `config/sample.toml` y futuro `config/prod.toml` apuntan `[auth].resolver` al `oauth_resolver` productivo. Solo `config/playwright.toml` (artefacto de `qa-e2e`) lo apunta al test resolver.
- **Test resolver gated por environment + secret/header controls**: ADR-003 L1-L4 (archivo separado, config explícita, runtime guard `if env=='prod' raise`, loud logging).
- **`provider='test'` documentado como interno/reservado**: ningún flujo de UI productivo permite a un usuario final crear filas con `provider='test'`. El único path es el test resolver, gated por config.
- **Real-user metrics filtran `provider IN ('google', 'microsoft')`**: convención obligatoria en cualquier query de métricas, reporting, exports o BI. Documentada en este §4.1 y referenciada desde futuras specs de telemetría.
- **Cleanup endpoint elimina test-owned data safely**: `qa-e2e` provee `POST /pdfs/_test/cleanup` con guard runtime (404 si resolver no es test). En el setup/teardown de Playwright se garantiza que los test users no acumulan datos entre runs.

## 5. Criterios de aceptación

1. Migration `003_users_table.py` aplicada en local sin errores. RLS policy creada.
2. `framework/auth/external_jwks.py` cachea JWKS Google + Microsoft con TTL 24h; recupera en miss; sirve cache si fetch falla.
3. `framework/auth/external_validators.py` valida correctamente `id_token` Google y Microsoft; rechaza con 401 cualquier `iss`/`aud`/`exp`/firma incorrecta; rechaza con 403 Google sin `email_verified`.
4. `framework/auth/oauth_resolver.py` integra dispatch + validate + lazy upsert + GUC; retorna `CurrentUser`.
5. `GET /auth/me` con `Authorization: Bearer <id_token Google>` válido → 200 con perfil.
6. `GET /auth/me` con `Authorization: Bearer <id_token Microsoft>` válido del tenant configurado → 200 con perfil.
7. `GET /auth/me` sin Bearer → 401.
8. `GET /auth/me` con id_token Microsoft de OTRO tenant → 401 (single-tenant filter).
9. `POST /auth/logout` retorna 200.
10. `<login-component>` con dos botones funcionales en mobile (responsive ≤414px).
11. Login E2E manual con cuenta Google → llega a `/app`.
12. Login E2E manual con cuenta Microsoft del tenant → llega a `/app`.
13. Logout limpia tokens + redirige a `/login`.
14. Coverage backend `framework/auth/` ≥ 80% (`pytest --cov=framework.auth --cov-fail-under=80`).
15. Tests RLS (5) + JWKS cache (4) + validators (10) + resolver (8) + lookup_cache (3) ≥ 30 tests passing.
16. `/health/readiness` HTTP 200 con resolver real activo.

## 6. Riesgos

| Riesgo | Severidad | Mitigación |
|---|---|---|
| GIS SDK rompe con FedCM en browsers no soportados | Media | GIS provee fallback automático a button flow tradicional |
| Microsoft cambia formato de `oid` claim | Baja | RFC OIDC garantiza estabilidad de `oid`/`sub` |
| Cache de JWKS sirve key revocada | Media | TTL 24h aceptable según best practices Google/MS; key rotation typical es semanal+ |
| Cache user lookup queda stale tras email change en proveedor | Baja | Self-healing: validator detecta email mismatch → re-upsert |
| Nuevo dev no tiene cuenta del tenant Entra | Baja | Lo invitas como External User al tenant, o usa Google |
| Tester sin Google account ni Entra | Aceptado | Es la consecuencia explícita del scope; UX en login ofrece link "Crear Google Account" |
| FedCM blocked by user's browser settings | Baja | GIS automáticamente fallbacks al modo non-FedCM |
| OAuth consent screen Google requiere validación si scopes son sensitive | N/A | Usamos `openid email profile` (no sensitive) |
| Owner role bypassa RLS en local | Aceptado | Documentado; v0.2.0 introduce roles separados |

## 7. Decisiones diferidas a v0.2.0+

- Refresh tokens / silent refresh.
- Account linking (Google + Microsoft mismo user).
- Magic link / email + OTP.
- 2FA / MFA / Passkeys / WebAuthn.
- Admin RBAC granular (roles dinámicos en DB; preparado el modelo).
- Account deletion / GDPR data export.
- Login con Apple, Facebook, etc.
- Microsoft photo via Graph API + scope `User.Read`.
- `FORCE ROW LEVEL SECURITY` con role runtime separado (`miluca_app`).
- Logout server-side / revoke tokens.
- Multi-tenant Microsoft (Modo C).
- Migración a Modelo B (mint own JWT) si se necesita custom claims/blacklist.

## 8. Glosario

- **Modelo A** (Federation pure): backend valida `id_token` del proveedor en cada request. No emite token propio.
- **Modelo B** (mint own JWT): backend emite session JWT propio tras validar `id_token` externo. Descartado para v0.1.0.
- **GIS** (Google Identity Services): SDK JS oficial de Google para login web. Reemplaza al deprecated `gapi.auth2`. Usa FedCM bajo el capó.
- **FedCM** (Federated Credential Management API): API browser estándar (W3C) para flujos OIDC sin 3rd-party cookies. Chrome 108+.
- **MSAL** (Microsoft Authentication Library): SDK Microsoft para auth. Versión Angular v4.
- **JWKS** (JSON Web Key Set): endpoint público con las public keys del proveedor para validar firmas RS256.
- **RLS** (Row-Level Security): feature Postgres que filtra filas automáticamente según una política y una GUC seteada por sesión/transacción.
- **GUC** (Grand Unified Configuration): variable de configuración Postgres custom (e.g., `app.current_user_id`) seteable por sesión/transacción.
- **`oid`** (Object ID): identificador inmutable del usuario en Microsoft Entra. Estable dentro de un tenant.
- **`sub`** (Subject): claim estándar OIDC. Estable; en Google es string numérico.
- **CurrentUser**: dataclass del framework que encapsula el usuario autenticado para una request.
- **`provider_subject`**: campo en tabla `users` que guarda `oid` (Microsoft) o `sub` (Google).

## 9. Implementación — capas y status

| Capa | Estado | Output |
|---|---|---|
| **1** — OpenAPI 3.2.0 baseline | ✅ DONE (entregada vía `framework-base@v0.1.1`) | `backend/openapi.{yaml,json}` versionados |
| **2** — `setup_oauth.sh` + cleanup config | ✅ DONE | Microsoft App Registration single-tenant + Google manual config + cleanup `app_client_secret` |
| **3** — Backend auth primitives | 🟡 IN PROGRESS — primer round implementó Modelo B; pendiente revert + rebuild en Modelo A | Migration 003 + `external_jwks.py` + `external_validators.py` + `oauth_resolver.py` (rewrite) + `users_repo.py` + `lookup_cache.py` |
| **4** — Endpoints `app/auth/` | ⏸ PENDING | `GET /auth/me` + `POST /auth/logout` |
| **5** — Frontend Angular | ⏸ PENDING | `AuthService` + GIS + MSAL + `<login-component>` + interceptor + guard |

### Desglose Capa 3 — qué se mantiene, qué se revierte, qué falta

| Bucket | % aprox | Detalle |
|---|---|---|
| 🟢 **Útil + se mantiene** | **30%** | Migration 003 (table users + RLS) · `framework/auth/users_repo.py` · `framework/auth/current_user.py` · `framework/api/auth.py` (resolve_dev_user) · `tests/integration/test_rls_users.py` (5 tests) · `infra/scripts/local-up.sh` CREATEROLE |
| 🔴 **Hecho bajo Modelo B → SE REVIERTE** | **15%** | `framework/auth/jwt_utils.py` (DELETE 130 líneas) · `tests/unit/auth/test_jwt_utils.py` (DELETE 12 tests) · `framework/auth/oauth_resolver.py` (REWRITE) · `tests/unit/auth/test_oauth_resolver.py` (REWRITE) · TOML keys `[auth].jwt_*` (DROP 4 keys) · TOML keys `[auth.google].client_secret` y `[auth.google].redirect_uri` (DROP) · `setup_oauth.sh` sección "JWT signing key" (DROP ~25 líneas) · `setup_oauth.sh` prompt `client_secret` Google (DROP) · `framework/auth/__init__.py` exports jwt items (DROP) |
| 🟡 **Pendiente — Modelo A primitives** | **45%** | `framework/auth/external_jwks.py` (CREATE) · `framework/auth/external_validators.py` (CREATE) · `framework/auth/lookup_cache.py` (CREATE) · `framework/auth/oauth_resolver.py` Modelo A (CREATE en lugar del reescribido) · Tests nuevos (~25): jwks (4), validators (10), resolver (8), lookup_cache (3) · Wire `[auth].resolver = framework.auth.oauth_resolver:resolve_oauth_user` |
| 🟡 **Pendiente — Cleanup smells** | **10%** | C1 drop CurrentUser re-export · C2 tighten CurrentUserDep typing · C3 drop fastapi-azure-auth · C4 drop msal · C5 fix __init__ docstring · C6 rephrase setup_oauth comment · C7 clarify sample.toml comment |

## 10. Referencias

- [Google Identity Services](https://developers.google.com/identity/gsi/web/guides/overview) (mayo 2026)
- [FedCM W3C spec](https://w3c-fedid.github.io/FedCM/)
- [MSAL Angular v4](https://github.com/AzureAD/microsoft-authentication-library-for-js/tree/dev/lib/msal-angular)
- [OIDC Core 1.0](https://openid.net/specs/openid-connect-core-1_0.html)
- [PostgreSQL Row-Level Security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)
- `framework-base@v0.1.0` — auth scaffold backend (`CurrentUser`, resolver pattern, dependency injection).
- `framework-base@v0.1.1` — OpenAPI 3.2.0.
- Plan maestro de sesión §10 (CurrentUser dataclass) y §11 (UserAccount frontend interface).
