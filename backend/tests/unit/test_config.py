"""Tests del Settings TOML loader + override por env vars."""

from __future__ import annotations

import os
import textwrap
from pathlib import Path

import pytest


def _write_toml(tmp_path: Path, content: str) -> Path:
    p = tmp_path / "test_local.toml"
    p.write_text(textwrap.dedent(content), encoding="utf-8")
    return p


@pytest.fixture(autouse=True)
def _isolate_settings(monkeypatch):
    """Limpia caché entre tests + remueve env vars de override."""
    # Reset lru_cache de get_settings entre tests
    from framework import config as _cfg

    _cfg.get_settings.cache_clear()
    # Remover env overrides que podrían afectar tests
    for key in list(os.environ):
        if key.startswith("MILUCA_"):
            monkeypatch.delenv(key, raising=False)
    yield
    _cfg.get_settings.cache_clear()


def test_minimal_toml_loads(tmp_path, monkeypatch):
    """Un TOML mínimo carga con defaults para campos no especificados."""
    cfg = _write_toml(
        tmp_path,
        """
        [storage]
        postgres_dsn = "postgresql://u:p@localhost/db"
        backend = "file"

        [blob]
        connection_string = "DefaultEndpointsProtocol=http;AccountName=test;AccountKey=AAA="

        [foundry]
        project_endpoint = "https://test.example.com"

        [auth]
        jwt_signing_key = "test-key-32bytes-padding-padding!!"
        """,
    )
    monkeypatch.setenv("MILUCA_CONFIG_PATH", str(cfg))

    # Re-importar para que tome el path nuevo
    from framework.config import get_settings

    get_settings.cache_clear()
    s = get_settings()

    assert s.app.title == "miluca API"  # default
    assert s.app.environment == "local"  # default
    assert s.storage.backend == "file"
    assert s.storage.postgres_dsn == "postgresql://u:p@localhost/db"
    assert s.foundry.project_endpoint == "https://test.example.com"


def test_env_var_override_nested(tmp_path, monkeypatch):
    """`MILUCA_API__PORT` overridea `[api].port` del TOML."""
    cfg = _write_toml(
        tmp_path,
        """
        [api]
        port = 8000

        [blob]
        connection_string = "DefaultEndpointsProtocol=http;AccountName=test;AccountKey=AAA="

        [storage]
        postgres_dsn = "postgresql://u:p@localhost/db"

        [foundry]
        project_endpoint = "https://test.example.com"

        [auth]
        jwt_signing_key = "test-key"
        """,
    )
    monkeypatch.setenv("MILUCA_CONFIG_PATH", str(cfg))
    monkeypatch.setenv("MILUCA_API__PORT", "9999")

    from framework.config import get_settings

    get_settings.cache_clear()
    s = get_settings()
    assert s.api.port == 9999


def test_workflow_factories_map(tmp_path, monkeypatch):
    """`[workflows.factories]` se carga como dict."""
    cfg = _write_toml(
        tmp_path,
        """
        [storage]
        postgres_dsn = "postgresql://u:p@localhost/db"

        [blob]
        connection_string = "X"

        [foundry]
        project_endpoint = "https://x"

        [auth]
        jwt_signing_key = "k"

        [workflows.factories]
        echo = "workflows.echo.workflow:create_echo"
        another = "module.path:func"
        """,
    )
    monkeypatch.setenv("MILUCA_CONFIG_PATH", str(cfg))

    from framework.config import get_settings

    get_settings.cache_clear()
    s = get_settings()
    assert s.workflows.factories == {
        "echo": "workflows.echo.workflow:create_echo",
        "another": "module.path:func",
    }


def test_missing_config_file_exits(tmp_path, monkeypatch):
    """Si el archivo TOML no existe, get_settings sale con SystemExit."""
    monkeypatch.setenv("MILUCA_CONFIG_PATH", str(tmp_path / "nonexistent.toml"))

    from framework.config import get_settings

    get_settings.cache_clear()
    with pytest.raises(SystemExit):
        get_settings()
