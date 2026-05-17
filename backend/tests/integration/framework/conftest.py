"""Fixtures compartidas para tests integration del framework de bootstrap.

Cierre **GAP-U** (rubber-duck #6, plan §9 H-2.6): el patrón "stub
`configure_logging` + `_registry.startup/shutdown` + `log_mounted_features`
para preservar `structlog.testing.capture_logs()`" se replica en cada test
integration del lifespan. Sin esta promoción, T2.12 (mount health) y T2.13
(migration health) duplicarían la lógica con riesgo de divergencia silenciosa.

**Las fixtures aquí son opt-in (no `autouse=True`)**: tests que SÍ requieren
`configure_logging` real (ej. tests de logging end-to-end) no las invocan.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI


@pytest.fixture
def stub_lifespan_dependencies(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reemplaza dependencias externas del lifespan para tests integration:

    1. `_registry.startup` → no monta providers reales (Foundry/Blob/Storage);
       solo inicializa `app.state.health = {}` y `app.state.ready = False`
       como hace el `BootRegistry.startup` real.
    2. `_registry.shutdown` → no-op (no providers que cerrar).
    3. `log_mounted_features` → no-op (no features aplicacionales en estos tests).
    4. **`configure_logging` → no-op** (CRÍTICO para H-2.5/H-2.6/H-2.5):
       `configure_logging` reinstala todos los `structlog` processors,
       eliminando el processor `capture_logs` instalado por el test. Sin
       este stub, `with structlog.testing.capture_logs() as captured`
       NO captura ningún evento emitido desde dentro del lifespan.

    Patrón mutation-safe: si alguien borra el stub de `configure_logging`,
    todos los tests que verifican `captured` events fallan inmediatamente.
    """
    from framework.core.bootstrap import lifespan as lifespan_module

    async def _fake_startup(_app: FastAPI) -> None:
        _app.state.health = {}
        _app.state.ready = False

    async def _fake_shutdown(_app: FastAPI) -> None:
        return None

    monkeypatch.setattr(lifespan_module._registry, "startup", _fake_startup)
    monkeypatch.setattr(lifespan_module._registry, "shutdown", _fake_shutdown)
    monkeypatch.setattr(lifespan_module, "configure_logging", lambda *_a, **_kw: None)

    import framework.api.server as server_module

    monkeypatch.setattr(server_module, "log_mounted_features", lambda _a: None)
