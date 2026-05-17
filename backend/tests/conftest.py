"""conftest — configuración pytest compartida."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Asegura que `src/` esté en sys.path para que `import framework...` funcione.
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_BACKEND_ROOT / "src"))


@pytest.fixture
def test_settings(monkeypatch, tmp_path):
    """Fixture que apunta a un TOML mínimo válido y limpia el cache de Settings.

    Modelo A federación pura: sin jwt_signing_key, jwt_issuer, jwt_audience,
    jwt_ttl_seconds (no se emite token propio).
    """
    toml = tmp_path / "test.toml"
    toml.write_text(
        """
[app]
title = "miluca-test"
environment = "local"

[storage]
backend = "file"
file_dir = "./.local/data-test"
postgres_auto_migrate = false
enabled_providers = []

[auth]
resolver = "framework.api.auth:resolve_dev_user"

[auth.google]
client_id = ""
scopes    = "openid email profile"

[auth.microsoft]
tenant_id     = ""
app_client_id = ""
scopes        = "openid email profile"

[workflows]
factories = {}

[widgets]
result_widgets_path = "result_widgets.json"
""".strip()
    )
    monkeypatch.setenv("MILUCA_CONFIG_PATH", str(toml))

    from framework.config import get_settings
    get_settings.cache_clear()
    settings = get_settings()
    yield settings
    get_settings.cache_clear()


@pytest.fixture
def test_settings_for_dispatch(monkeypatch, tmp_path):
    """Settings con providers configurados — para tests del dispatcher."""
    toml = tmp_path / "test.toml"
    toml.write_text(
        """
[app]
title = "miluca-test"
environment = "local"

[storage]
backend = "file"
file_dir = "./.local/data-test"
postgres_auto_migrate = false
enabled_providers = []

[auth]
resolver = "framework.api.auth:resolve_dev_user"

[auth.google]
client_id = "my-google-client-id"
scopes    = "openid email profile"

[auth.microsoft]
tenant_id     = "test-tenant"
app_client_id = "my-ms-client-id"
scopes        = "openid email profile"

[workflows]
factories = {}

[widgets]
result_widgets_path = "result_widgets.json"
""".strip()
    )
    monkeypatch.setenv("MILUCA_CONFIG_PATH", str(toml))

    from framework.config import get_settings
    get_settings.cache_clear()
    settings = get_settings()
    yield settings
    get_settings.cache_clear()
