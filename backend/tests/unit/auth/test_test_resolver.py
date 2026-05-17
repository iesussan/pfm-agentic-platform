"""TDD para framework.auth.test_resolver (qa-e2e@0.1.0 T1.7).

Cubre los 4 tests obligatorios de plan §5 + tasks T1.7:
- test_guard_raises_when_prod_env
- test_decode_jwt_alg_none_returns_claims
- test_cache_hit_skips_db
- test_upsert_uses_provider_test_literal
"""

from __future__ import annotations

import base64
import importlib
import json
import sys
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers para construir JWTs alg=none
# ---------------------------------------------------------------------------
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_jwt(claims: dict) -> str:
    header = _b64url(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    payload = _b64url(json.dumps(claims).encode())
    return f"{header}.{payload}.fake-sig"


# ---------------------------------------------------------------------------
# T1.7.1 — Guard runtime anti-prod
# ---------------------------------------------------------------------------
def test_guard_raises_when_prod_env() -> None:
    """T1.3 + T2.9 — Importar el módulo con environment='prod' debe abortar con ConfigError."""
    # Si el módulo ya fue importado en otro test, hay que removerlo del cache.
    sys.modules.pop("framework.auth.test_resolver", None)

    fake_settings = MagicMock()
    fake_settings.app.environment = "prod"

    from framework.errors import ConfigError

    with patch("framework.config.get_settings", return_value=fake_settings):
        with pytest.raises(ConfigError, match="test_resolver loaded in prod"):
            importlib.import_module("framework.auth.test_resolver")

    # Cleanup: remover el módulo medio-importado para no contaminar otros tests.
    sys.modules.pop("framework.auth.test_resolver", None)


def test_guard_allows_local_env() -> None:
    """Sanity check: con environment='local' el módulo se importa sin error."""
    sys.modules.pop("framework.auth.test_resolver", None)
    # No mock — usa la config real de la suite (que es local).
    module = importlib.import_module("framework.auth.test_resolver")
    assert hasattr(module, "resolve_test_user")
    assert hasattr(module, "decode_jwt_payload")


# ---------------------------------------------------------------------------
# T1.7.2 — Decode JWT alg=none
# ---------------------------------------------------------------------------
def test_decode_jwt_alg_none_returns_claims() -> None:
    """T1.2 — decode_jwt_payload retorna exactamente las claims dadas."""
    from framework.auth.test_resolver import decode_jwt_payload

    claims = {
        "sub": "11111111-1111-1111-1111-111111111111",
        "email": "test-11111111@miluca.local",
        "name": "Test User Alpha",
        "iss": "miluca-test",
        "exp": 9999999999,
    }
    jwt = make_jwt(claims)
    result = decode_jwt_payload(jwt)
    assert result == claims


def test_decode_jwt_rejects_non_3_segments() -> None:
    """JWT con != 3 partes → 401."""
    from fastapi import HTTPException

    from framework.auth.test_resolver import decode_jwt_payload

    with pytest.raises(HTTPException) as exc:
        decode_jwt_payload("only.two")
    assert exc.value.status_code == 401


def test_decode_jwt_rejects_invalid_base64() -> None:
    """Base64 inválido → 401."""
    from fastapi import HTTPException

    from framework.auth.test_resolver import decode_jwt_payload

    with pytest.raises(HTTPException) as exc:
        decode_jwt_payload("header.!!!not-base64!!!.sig")
    assert exc.value.status_code == 401


# ---------------------------------------------------------------------------
# T1.7.3 — Cache hit skips DB
# ---------------------------------------------------------------------------
def test_cache_hit_skips_db() -> None:
    """T1.2 / D12 — segunda llamada con mismo sub NO ejecuta upsert."""
    import framework.auth.test_resolver as tr

    # Limpiar cache para empezar limpio.
    tr._test_user_cache.clear()

    fake_user_id = "fake-uuid-1234"
    upsert_calls = []

    def fake_upsert(sub: str, email: str, display_name: str) -> str:
        upsert_calls.append(sub)
        return fake_user_id

    with patch.object(tr, "_upsert_test_user", side_effect=fake_upsert):
        # Primera llamada → cache miss → llama upsert
        uid1 = tr._resolve_user_id_cached("sub-abc", "a@x.com", "Alice")
        # Segunda llamada con mismo sub → cache hit → NO llama upsert
        uid2 = tr._resolve_user_id_cached("sub-abc", "a@x.com", "Alice")

    assert uid1 == fake_user_id
    assert uid2 == fake_user_id
    assert upsert_calls == ["sub-abc"], "upsert debe ejecutarse exactamente una vez"


def test_cache_distinguishes_subs() -> None:
    """Subs distintos van por upsert distinto."""
    import framework.auth.test_resolver as tr

    tr._test_user_cache.clear()
    calls = []

    def fake_upsert(sub: str, email: str, display_name: str) -> str:
        calls.append(sub)
        return f"uuid-{sub}"

    with patch.object(tr, "_upsert_test_user", side_effect=fake_upsert):
        tr._resolve_user_id_cached("sub-a", "a@x.com", "A")
        tr._resolve_user_id_cached("sub-b", "b@x.com", "B")
        tr._resolve_user_id_cached("sub-a", "a@x.com", "A")  # cache hit

    assert calls == ["sub-a", "sub-b"]


# ---------------------------------------------------------------------------
# T1.7.4 — Upsert usa provider='test'
# ---------------------------------------------------------------------------
def test_upsert_uses_provider_test_literal() -> None:
    """T1.2 / D4 — el SQL ejecutado por _upsert_test_user pasa 'test' como provider.

    Verifica el SQL parametrizado: el INSERT debe enviar exactamente 'test'
    en la posición del placeholder `provider`.
    """
    import framework.auth.test_resolver as tr

    captured_args = []

    class FakeCursor:
        def execute(self, sql: str, params: tuple) -> None:
            captured_args.append((sql, params))

        def fetchone(self) -> tuple:
            return ("fake-user-id-uuid",)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeConn:
        def cursor(self) -> FakeCursor:
            return FakeCursor()

        def commit(self) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    with patch("framework.auth.test_resolver.psycopg.connect", return_value=FakeConn()):
        user_id = tr._upsert_test_user("sub-test-1", "x@y.com", "Test User")

    assert user_id == "fake-user-id-uuid"
    assert len(captured_args) == 1
    _sql, params = captured_args[0]
    # Estructura del INSERT: (email, provider, provider_subject, display_name, picture_url, last_login_at)
    assert params[1] == "test", f"provider debe ser 'test', recibido {params[1]!r}"
    assert params[2] == "sub-test-1"
    assert params[0] == "x@y.com"
