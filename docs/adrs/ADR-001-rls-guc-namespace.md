# ADR-001 — RLS GUC namespace `app.current_user_id`

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-05-10 |
| **Deciders** | jesus (owner), reviewed during cross-feature audit pre-`gestion-pdfs@v0.1.0` |
| **Bump** | `auth-oauth@v0.1.1` (PATCH bump — internal rename, no API contract change) |

## Context

miluca usa **Row-Level Security** (RLS) de Postgres para garantizar que un usuario solo vea sus propias filas en tablas tenant-scoped (`users`, próximamente `pdfs`, `transactions`, `monthly_analyses`).

El mecanismo: una variable de sesión Postgres (GUC = "Grand Unified Configuration") que el backend setea con `SET LOCAL <nombre> = '<user_id>'` al inicio de cada request autenticada. Las políticas RLS de cada tabla leen `current_setting('<nombre>', true)` para filtrar filas al `user_id` correcto.

Durante la implementación inicial de `auth-oauth@v0.1.0` se eligió el nombre `miluca.current_user_id`. Durante el audit pre-`gestion-pdfs` se cuestionó:

> "`app.user_id` suena estándar para cualquier aplicación o incluso `app.current_user_id`. `miluca` no es necesario a nivel lenguaje ubicuo."

## Decision

Adoptar **`app.current_user_id`** como nombre de la GUC en todo el stack.

## Rationale

| Criterio | `miluca.current_user_id` (rechazado) | `app.user_id` (rechazado) | **`app.current_user_id`** ✅ |
|---|---|---|---|
| Convención industria | ✗ Único de miluca | △ Más corto | ✓ Convención estándar Postgres RLS (Supabase, Neon, AWS RDS, PostgREST) |
| Desacoplado del producto | ✗ Hardcodea nombre del producto | ✓ | ✓ |
| Semántico (no ambiguo) | ✓ | ✗ `user_id` ambiguo (¿FK? ¿actor?) | ✓ `current_user_id` explícito: actor de la request |
| Refactor cost | — | — | Bajo (1 migration + 1 archivo código + 1 archivo test) |
| Resiliente a rename del producto | ✗ Si miluca → otrocosa, romper schema | ✓ | ✓ |

## Convention

- Namespace `app.*` reservado para custom GUCs de miluca.
- Sufijo `current_*` para variables que representan estado del request actual (user, tenant, etc.).
- Otras GUCs futuras seguirán este patrón: `app.current_tenant_id`, `app.current_role`, etc.

## Consequences

### Positivas
- Schema consistente con docs públicas Postgres y stack standards.
- Si el producto se renombra, schema no requiere migration.
- Onboarding de nuevos devs es trivial — ven `app.current_user_id` y entienden inmediato.

### Negativas / Trade-offs
- Si comparte DB con otra aplicación que usa `app.*`, posible colisión teórica. Mitigación: miluca corre en DB dedicada (`miluca` DB en Postgres compartido); colisión no aplica.

### Migration path
- `auth-oauth@v0.1.0` ya implementó `miluca.current_user_id`. Se aplica:
  - Migration `005_rename_guc_app_namespace.py` que recrea la policy con el nuevo GUC name.
  - `framework/auth/users_repo.py::_set_rls_user` setea `app.current_user_id`.
  - Tests integration actualizados.
- Bump `auth-oauth@v0.1.1` (PATCH — no rompe ninguna contract externa).
- v0.1.0 snapshot `versions/v0.1.0/` queda INMUTABLE (es histórico).
- Specs futuros (`gestion-pdfs`, `analisis-pdf-bcp-visa`) adoptan `app.current_user_id` desde día 1.

## References

- [PostgreSQL Row Security Policies](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)
- [Supabase RLS guide](https://supabase.com/docs/guides/auth/row-level-security) — usa `auth.uid()` equivalente conceptual
- [Neon RLS docs](https://neon.tech/docs/guides/neon-rls) — también `app.*` convention
- `auth-oauth/CHANGELOG.md` `[0.1.1]` entry
- Migration `backend/alembic/versions/005_rename_guc_app_namespace.py`
