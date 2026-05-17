"""framework.auth — primitivos de autenticación reusables.

Este módulo encapsula las primitivas que cualquier feature puede consumir:

- `CurrentUser` dataclass — usuario autenticado de la request.
- `oauth_resolver:resolve_oauth_user` — resolver Modelo A (federación pura) que
  valida `Authorization: Bearer <id_token>` externo (Google/Microsoft) en cada
  request, hace upsert lazy del usuario en Postgres y setea la GUC RLS.
- `users_repo:UsersRepo` — psycopg sync repo sobre la tabla `users` con
  awareness de Row-Level Security (`app.current_user_id`).
- `external_jwks:ExternalJWKSCache` — cache TTL 24h de JWKS Google + Microsoft.
- `external_validators` — validadores RS256 per-provider + dispatcher por `iss`.
- `lookup_cache:UserLookupCache` — cache TTL 5min de `(provider, sub) → user_id`.

`framework.api.auth` re-exporta `CurrentUser` por back-compat (módulo del
placeholder `resolve_dev_user`).
"""

from framework.auth.current_user import CurrentUser

__all__ = ["CurrentUser"]
