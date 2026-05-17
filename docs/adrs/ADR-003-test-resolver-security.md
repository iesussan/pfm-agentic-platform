# ADR-003 — Test Auth Resolver para Playwright (ruta de autenticación test-only)

## Estado

proposed

## Contexto

La suite Playwright (`qa-e2e` feature) necesita ejercer el flow real frontend ↔ backend ↔ DB sin depender de los proveedores OAuth externos (Google GIS, Microsoft MSAL). El backend implementa Modelo A de federación pura (definido en `auth-oauth`): valida el `id_token` externo directamente contra el proveedor en cada request, sin emitir tokens propios. Esto significa que un JWT inventado **no pasa** el resolver real (`oauth_resolver.resolve_oauth_user`).

Necesitamos una **ruta de autenticación test-only** que cumpla simultáneamente:

1. Permitir que Playwright se autentique como cualquier `user_id` reservado sin tocar Google / Microsoft.
2. NO modificar la ruta de auth productiva ni relajar su validación.
3. Cumplir defense-in-depth para que un error de configuración no exponga la ruta de test en producción.

El config TOML ya soporta `[auth].resolver = "<modulo>:<funcion>"` como módulo Python plug-and-play. Por defecto apunta a `framework.auth.oauth_resolver:resolve_oauth_user`. La decisión es aprovechar ese punto de extensión para inyectar un resolver alternativo en configs de test.

## Decisión

Implementar la ruta de autenticación test-only como un **resolver separado** que vive en un archivo Python distinto y solo se carga cuando la config TOML lo apunta explícitamente. Esta capa **no desactiva la autenticación productiva** — agrega una vía paralela exclusivamente para E2E.

### Ubicación del código

```
backend/src/framework/auth/oauth_resolver.py    ← productivo (intocado)
backend/src/framework/auth/test_resolver.py     ← test-only, aislado (nuevo)
```

### Contrato del test resolver

1. Parsea `Authorization: Bearer <jwt>` donde `<jwt>` es estructuralmente válido (`header.payload.signature` con `alg: "none"` y firma cualquiera). NO valida la firma.
2. Decodifica el payload base64 y extrae `sub`, `email`, `name`.
3. Resuelve `user_id` con cache process-local (`sub` → `user_id`). En cache miss, ejecuta `INSERT ... ON CONFLICT DO UPDATE` directo en `users` con `provider='test'`, `provider_subject=sub`, vía SQL raw.
4. Retorna `CurrentUser(user_id=..., email=..., name=..., last_name="", auth_scheme="test")`.

NO se usa `users_repo.upsert_on_login` porque valida `provider in {"google","microsoft"}` — esa validación es correcta en código productivo y no debe relajarse. El test resolver implementa su propio INSERT con SQL raw.

### Config de test

`config/playwright.toml`:

```toml
[app]
environment = "local"   # NUNCA "prod"

[auth]
resolver = "framework.auth.test_resolver:resolve_test_user"

# resto = identico a local.toml (DB, Blob Azurite, etc.)
```

### Defense-in-depth (6 capas)

| L | Protección | Estado v0.1.0 |
|---|---|---|
| L1 | Código del test resolver en archivo separado (`test_resolver.py`). NO modifica `oauth_resolver.py` ni `users_repo.py`. | activa |
| L2 | Solo se activa si config TOML apunta explícitamente al módulo de test. `local.toml` y `sample.toml` siguen apuntando al resolver productivo. | activa |
| L3 | Runtime guard en `import-time`: si `settings.app.environment == "prod"` → `RuntimeError("test_resolver loaded in prod — refusing")`. Backend no arranca. | activa |
| L4 | Loud logging en boot: al primer request al resolver, log banner ASCII `⚠️ TEST AUTH RESOLVER ACTIVE — DO NOT EXPOSE PUBLICLY ⚠️`. | activa |
| L5 | CI gate de release: pipeline ejecuta `grep -rE "test_resolver" config/prod*.toml` y aborta si encuentra match. | **deuda** (no hay CI todavía; tracked en backlog `qa-e2e@v0.2.0`) |
| L6 | Docker multi-stage: la imagen de producción elimina `test_resolver.py` del binary antes del `FROM scratch`. | **deuda** (no hay deploy Azure todavía; tracked en backlog `infra-base`) |

L1-L4 son suficientes para v0.1.0 en desarrollo local. L5 y L6 se promueven a `accepted` cuando exista CI y deploy productivo respectivamente.

### Endpoint test-only `POST /pdfs/_test/cleanup`

Como parte del mismo patrón, el endpoint de cleanup que Playwright necesita para mantener determinismo entre runs solo se expone cuando el resolver de test está activo:

```python
@router.post("/_test/cleanup", status_code=204)
async def cleanup_test_user(user, repo, blob):
    if get_settings().auth.resolver != "framework.auth.test_resolver:resolve_test_user":
        raise HTTPException(status_code=404, detail="not found")
    # hard-delete + blob cleanup
```

Mismo principio L2: requiere que el TOML apunte al resolver de test para que el endpoint exista runtime.

## Consecuencias

### Positivas

- Ruta de test aislada del código productivo (auditable por archivo).
- Aprovecha un punto de extensión que ya existe (`[auth].resolver`).
- Compatible con OWASP A07 (no debilita el path de auth real) y A05 (la misconfiguración requiere editar TOML *y* desplegar — dos errores conscientes que L3 captura).
- Tests pueden ejercer DB y Blob reales, atrapando bugs de integración que los mocks puros no detectan.

### Negativas

- Requiere disciplina de no apuntar `config/prod.toml` al test_resolver. L3 mitiga la mayoría del riesgo runtime.
- L5 y L6 quedan como deuda hasta que existan CI y deploy productivo.
- `test_resolver.py` queda físicamente presente en el repo y en el binary de v0.1.0 (mitigable con L6 cuando aplique).

### Rechazadas

- **Toggle dentro del resolver real** (`if env=="test": skip-validation`): mezcla la lógica de test con código productivo, viola OWASP A07.
- **Mock total a nivel HTTP en Playwright** (route interception): no ejercita backend real; oculta bugs de integración.
- **Cuentas reales en Google / Microsoft con OAuth completo**: frágil (popups), lento, requiere secretos en CI.

## Features afectados

- `FEATURES/qa-e2e/spec.md` — implementa esta ADR como parte de Capa 1.
- `FEATURES/auth-oauth/spec.md` — heredará la convención `[auth].resolver` plug-and-play (ya existente).
- `FEATURES/gestion-pdfs/spec.md` — endpoint `_test/cleanup` se agrega en `app/pdfs/routes.py` con guard runtime (no cambia funcionalidad pública).

## Referencias

- `docs/adrs/ADR-002-testing-strategy.md` — pirámide de tests.
- [OWASP Top 10 — A07:2021 Identification and Authentication Failures](https://owasp.org/Top10/A07_2021-Identification_and_Authentication_Failures/).
- [OWASP Top 10 — A05:2021 Security Misconfiguration](https://owasp.org/Top10/A05_2021-Security_Misconfiguration/).
- `backend/src/framework/auth/oauth_resolver.py` — patrón a paralelizar.
- `backend/src/framework/auth/users_repo.py` — `upsert_on_login` valida `provider`; razón por la que el test resolver usa SQL raw.
