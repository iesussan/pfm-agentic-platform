"""Integration test: RLS de la tabla `users`.

Verifica que la policy `user_self_access` filtra correctamente al setear la
GUC `app.current_user_id`. Se ejecuta contra el Postgres local levantado
por `infra/scripts/local-up.sh` (skipped si no hay DB disponible).

NOTA arquitectónica (v0.1.0): el role runtime `miluca` actualmente ES dueño
de la tabla `users`, por lo que **bypassea RLS por default**. Para validar
que la policy SQL es correcta de todos modos, este test crea un role
temporal `miluca_test_app` (no owner) y hace `SET LOCAL ROLE` para que RLS
se aplique. En v0.2.0 se va a introducir separación de roles
(`miluca_admin` para migrations + login, `miluca_app` sin BYPASSRLS para
runtime); ese cambio hará innecesario el `SET ROLE` aquí.
"""

from __future__ import annotations

import uuid

import psycopg
import pytest
from psycopg.rows import dict_row

from framework.auth.users_repo import UsersRepo
from framework.config import get_settings


def _has_postgres() -> bool:
    """Prueba conexión rápida; skip si no hay DB."""
    try:
        dsn = get_settings().storage.postgres_dsn
        if not dsn:
            return False
        with psycopg.connect(dsn, connect_timeout=2) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return True
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(
    not _has_postgres(),
    reason="Requires local Postgres (infra/scripts/local-up.sh)",
)


_TEST_APP_ROLE = "miluca_test_app"


@pytest.fixture(scope="module", autouse=True)
def _ensure_test_role():
    """Crea un role no-owner temporal para que RLS se aplique en los tests.

    Necesita CREATEROLE en el role runtime (miluca). El script
    `infra/scripts/local-up.sh` lo concede automáticamente.
    """
    dsn = get_settings().storage.postgres_dsn
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (_TEST_APP_ROLE,))
        exists = cur.fetchone() is not None
        if not exists:
            cur.execute(f"CREATE ROLE {_TEST_APP_ROLE} NOLOGIN")
        cur.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON users TO {_TEST_APP_ROLE}"
        )
        # Para que `SET ROLE` funcione, miluca debe ser miembro del role.
        cur.execute(f"GRANT {_TEST_APP_ROLE} TO CURRENT_USER")
    yield


@pytest.fixture
def repo() -> UsersRepo:
    settings = get_settings()
    return UsersRepo(settings.storage.postgres_dsn)


@pytest.fixture
def two_users(repo: UsersRepo):
    """Crea 2 users para el test, los limpia al final."""
    sub_a = f"test-rls-a-{uuid.uuid4()}"
    sub_b = f"test-rls-b-{uuid.uuid4()}"

    user_a = repo.upsert_on_login(
        provider="google",
        provider_subject=sub_a,
        email=f"a-{uuid.uuid4()}@test.miluca.local",
        display_name="User A",
    )
    user_b = repo.upsert_on_login(
        provider="microsoft",
        provider_subject=sub_b,
        email=f"b-{uuid.uuid4()}@test.miluca.local",
        display_name="User B",
    )

    yield user_a, user_b

    dsn = get_settings().storage.postgres_dsn
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM users WHERE provider_subject IN (%s, %s)",
            (sub_a, sub_b),
        )
        conn.commit()


def test_rls_filters_by_guc_with_non_owner_role(repo: UsersRepo, two_users) -> None:
    """Con SET ROLE a role no-owner, la policy filtra cross-tenant."""
    user_a, user_b = two_users
    dsn = get_settings().storage.postgres_dsn

    # Lookup A con su propio user_id usando role app → encuentra
    with psycopg.connect(dsn, row_factory=dict_row) as conn, conn.cursor() as cur:
        cur.execute(f"SET LOCAL ROLE {_TEST_APP_ROLE}")
        cur.execute(
            "SELECT set_config('app.current_user_id', %s, true)", (str(user_a.id),)
        )
        cur.execute("SELECT id FROM users WHERE id = %s", (str(user_a.id),))
        row_self = cur.fetchone()

        # Cross-tenant: misma GUC=A pero query por id=B → RLS oculta la fila
        cur.execute("SELECT id FROM users WHERE id = %s", (str(user_b.id),))
        row_cross = cur.fetchone()
        conn.commit()

    assert row_self is not None and str(row_self["id"]) == user_a.id, (
        "user A debió ver su propia fila con GUC=A"
    )
    assert row_cross is None, "RLS debió ocultar user B cuando GUC=A"


def test_rls_fail_closed_when_guc_unset(two_users) -> None:
    """Sin GUC seteada (NULL) bajo role app, la policy no expone NINGUNA fila."""
    user_a, _ = two_users
    dsn = get_settings().storage.postgres_dsn

    with psycopg.connect(dsn, row_factory=dict_row) as conn, conn.cursor() as cur:
        cur.execute(f"SET LOCAL ROLE {_TEST_APP_ROLE}")
        cur.execute("SELECT id FROM users WHERE id = %s", (str(user_a.id),))
        row = cur.fetchone()
        conn.commit()

    assert row is None, (
        "Sin GUC y bajo role no-owner, la policy fail-closed debió ocultar todo"
    )


def test_owner_bypasses_rls_in_v_0_1_0(repo: UsersRepo, two_users) -> None:
    """Documentado: en v0.1.0 el role runtime `miluca` ES owner → bypass.

    `find_by_id` directamente seteando GUC funciona porque OWNER bypassa RLS.
    Este invariante documentado se rompe (intencionalmente) en v0.2.0 cuando
    se introduzca separación de roles.
    """
    user_a, user_b = two_users
    found_a = repo.find_by_id(user_a.id)
    found_b = repo.find_by_id(user_b.id)
    assert found_a is not None and found_a.id == user_a.id
    assert found_b is not None and found_b.id == user_b.id


def test_upsert_idempotent_same_subject(repo: UsersRepo) -> None:
    """`upsert_on_login` con el mismo (provider, sub) actualiza, no duplica."""
    sub = f"test-upsert-{uuid.uuid4()}"
    email = f"u-{uuid.uuid4()}@test.miluca.local"
    try:
        u1 = repo.upsert_on_login(
            provider="google", provider_subject=sub, email=email, display_name="One"
        )
        u2 = repo.upsert_on_login(
            provider="google", provider_subject=sub, email=email, display_name="Two"
        )
        assert u1.id == u2.id, "El upsert debe reusar el mismo user.id"
        assert u2.display_name == "Two", "El display_name debe reflejar el último login"
    finally:
        dsn = get_settings().storage.postgres_dsn
        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE provider_subject = %s", (sub,))
            conn.commit()


def test_find_by_provider_subject(repo: UsersRepo, two_users) -> None:
    """Login flow lookup: encuentra por (provider, sub) sin saber user_id."""
    user_a, user_b = two_users

    found = repo.find_by_provider_subject("google", user_a.provider_subject)
    assert found is not None
    assert found.id == user_a.id

    found_b = repo.find_by_provider_subject("microsoft", user_b.provider_subject)
    assert found_b is not None
    assert found_b.id == user_b.id

    not_found = repo.find_by_provider_subject("google", "no-existe-zzz")
    assert not_found is None
