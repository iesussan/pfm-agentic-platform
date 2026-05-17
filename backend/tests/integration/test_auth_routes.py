"""Integration tests para `/auth/me` y `/auth/logout` (Capa 4).

Usa TestClient con el resolver mockeado para inyectar un CurrentUser controlado
sin necesidad de tener un id_token externo válido.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from framework.api.dependencies import resolve_current_user
from framework.auth.current_user import CurrentUser


@pytest.fixture
def app_with_mock_auth(test_settings_for_dispatch, monkeypatch):  # noqa: ARG001
    """Crea la app FastAPI y override el resolver para retornar un CurrentUser fijo."""
    from fastapi import Request
    from framework.api.server import create_app

    app = create_app()

    fake_user = CurrentUser(
        user_id="00000000-0000-0000-0000-000000000999",
        email="me@miluca.local",
        name="Test",
        last_name="Userx",
        auth_scheme="google",
    )

    async def _override_resolve() -> CurrentUser:
        return fake_user

    app.dependency_overrides[resolve_current_user] = _override_resolve
    return app, fake_user


def test_get_me_returns_current_user(app_with_mock_auth) -> None:
    app, fake_user = app_with_mock_auth
    with TestClient(app) as client:
        response = client.get("/auth/me", headers={"Authorization": "Bearer fake"})
    assert response.status_code == 200, f"unexpected response: {response.text}"
    payload = response.json()
    assert payload["user_id"] == fake_user.user_id
    assert payload["email"] == fake_user.email
    assert payload["name"] == fake_user.name
    assert payload["last_name"] == fake_user.last_name
    assert payload["auth_scheme"] == fake_user.auth_scheme


def test_get_me_without_bearer_401_via_oauth_resolver(test_settings_for_dispatch) -> None:  # noqa: ARG001
    """Construye app con resolver real (oauth) en lugar de dev → sin Bearer = 401."""
    from framework.api import dependencies as deps
    from framework.auth import oauth_resolver as ores
    from framework.api.server import create_app

    # Configurar resolver real overriding la cache (sin tocar TOML)
    deps._get_auth_resolver.cache_clear()
    deps._get_auth_resolver = lambda: ores.resolve_oauth_user  # type: ignore[assignment]
    ores._jwks_cache.cache_clear()
    ores._lookup_cache.cache_clear()
    ores._users_repo.cache_clear()

    app = create_app()
    with TestClient(app) as client:
        response = client.get("/auth/me")
    assert response.status_code == 401, f"unexpected: {response.text}"


def test_post_logout_returns_message(app_with_mock_auth) -> None:
    app, _ = app_with_mock_auth
    with TestClient(app) as client:
        response = client.post(
            "/auth/logout", headers={"Authorization": "Bearer fake"}
        )
    assert response.status_code == 200
    assert response.json()["message"] == "logged out"
