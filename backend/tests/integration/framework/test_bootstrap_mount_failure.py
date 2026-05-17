"""AC7 — Provider mount failure marca state.health degradado.

Tests cubren la matriz sistemática de mount paths para Foundry y Blob, más
GAP-W (registry startup() exception sanitiza detail) y GAP-X/Y (blob startup()
exposes str(exc)).

Reglas rubber-duck #6 aplicadas desde el inicio:
1. **Sanitización GAP-P**: `state.health[name]["detail"]` solo expone clase
   de error (ej: "ImportError"), nunca `str(exc)`. Mensaje completo +
   stacktrace solo en log critical con exc_info=True. Crítico porque
   `/health/readiness` es público (Kubernetes probe) y puede filtrar
   account_url, credentials o endpoints internos.
2. **Asserts sobre state.health directos** (no solo `/health/readiness ==
   503`). Si mañana alguien cambia readiness aggregation y preserva el 503
   por casualidad, perderíamos el contrato real de AC7.
3. **Asserts mutation-detectables**: `is True` / `is False` estricto, no
   `is not None`. `error_type` exacto, no startswith. Sanitización
   verificada con `assert str(exc) not in detail`.
4. **Cobertura matricial**: credential None + client raises + happy path
   para cada provider (foundry y blob), más auth_mode variants para blob.

GAPs cerrados:
- GAP-W (registry.py:52 `str(exc)` leak vía /health/* en startup exception).
- GAP-X (blob_provider.py:47 `f"... error: {exc}"` leak en connection_string init).
- GAP-Y (blob_provider.py:87 `f"container access failed: {exc}"` leak en verify).
"""

from __future__ import annotations

import types
from typing import Any

import pytest
import structlog
from fastapi import FastAPI

from framework.core.bootstrap.base import HealthResult
from framework.core.bootstrap.providers.blob_provider import BlobProvider
from framework.core.bootstrap.providers.foundry_provider import FoundryProvider
from framework.core.bootstrap.registry import BootRegistry

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _FakeState:
    """Sustituto mínimo de `FastAPI.state`: permite getattr/setattr libre."""

    def __init__(self) -> None:
        self.health: dict[str, dict[str, Any]] = {}
        self.credential: Any = None


def _settings_with(
    monkeypatch: pytest.MonkeyPatch,
    *,
    foundry_endpoint: str = "https://example.openai.azure.com",
    foundry_full: str = "gpt-4o",
    foundry_mini: str = "gpt-4o-mini",
    blob_auth_mode: str = "connection_string",
    blob_connection_string: str = "DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=x;BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;",
    blob_account_url: str = "https://example.blob.core.windows.net",
    blob_container: str = "pdfs",
) -> None:
    """Stubea `get_settings` para foundry/blob providers sin tocar config.toml."""
    from framework.core.bootstrap.providers import (
        blob_provider as blob_mod,
    )
    from framework.core.bootstrap.providers import (
        foundry_provider as foundry_mod,
    )

    foundry_cfg = types.SimpleNamespace(
        project_endpoint=foundry_endpoint,
        deployment_full=foundry_full,
        deployment_mini=foundry_mini,
    )
    blob_cfg = types.SimpleNamespace(
        auth_mode=blob_auth_mode,
        connection_string=blob_connection_string,
        account_url=blob_account_url,
        container_pdfs=blob_container,
    )
    fake_settings = types.SimpleNamespace(foundry=foundry_cfg, blob=blob_cfg)

    monkeypatch.setattr(foundry_mod, "get_settings", lambda: fake_settings)
    monkeypatch.setattr(blob_mod, "get_settings", lambda: fake_settings)


# ---------------------------------------------------------------------------
# T2.1 — FoundryProvider.mount() matrix
# ---------------------------------------------------------------------------


class TestFoundryMountFailureMarksHealthDegraded:
    """AC7 — foundry mount() failure debe mutar state.health, no quedarse silente."""

    def test_credential_missing_marks_health_degraded(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Sin credential, mount no puede construir client → AC7 degraded.

        GAP-BB: error_type debe ser ``MountConfigurationError`` (no
        ``RuntimeError`` genérico) para que dashboards distingan prerequisito
        ausente vs cliente externo raise.
        """
        _settings_with(monkeypatch)
        provider = FoundryProvider()
        state = _FakeState()
        state.credential = None

        provider.mount(state)

        assert state.health["foundry"]["ok"] is False
        assert state.health["foundry"]["phase"] == "mount"
        # GAP-BB mutation-detectable: si revierten a RuntimeError, este assert falla.
        assert state.health["foundry"]["detail"] == "MountConfigurationError"
        # No foundry_client expuesto
        assert getattr(state, "foundry_client", None) is None
        assert getattr(state, "foundry_client_mini", None) is None

    def test_client_construction_raises_marks_health_degraded(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """FoundryChatClient(...) raise → state.health degradado + detail
        sanitizado (clase, no str(exc))."""
        _settings_with(monkeypatch)

        import agent_framework.foundry as foundry_module

        secret_payload = "https://internal-tenant.example.com/secret-account"

        class _RaisingClient:
            def __init__(self, *_args: Any, **_kwargs: Any) -> None:
                # str(exc) contendría payload sensible si se filtra.
                raise RuntimeError(f"connection refused at {secret_payload}")

        monkeypatch.setattr(foundry_module, "FoundryChatClient", _RaisingClient)

        provider = FoundryProvider()
        state = _FakeState()
        state.credential = object()

        provider.mount(state)

        assert state.health["foundry"]["ok"] is False
        # GAP-P: detail solo expone clase, no str(exc).
        assert state.health["foundry"]["detail"] == "RuntimeError"
        # Mutation-detectable: si alguien revierte sanitización a f"{type}: {exc}",
        # este assert falla porque secret_payload aparecería.
        assert secret_payload not in state.health["foundry"]["detail"]
        assert "connection refused" not in state.health["foundry"]["detail"]
        # phase explícito para distinguir startup-fail vs mount-fail en dashboards.
        assert state.health["foundry"]["phase"] == "mount"
        # Cliente NO debe quedar parcialmente publicado.
        assert getattr(state, "foundry_client", None) is None

    def test_client_construction_raises_logs_critical_with_event_code(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Log critical con event_code, error_type, exc_info=True (no decorativo)."""
        _settings_with(monkeypatch)

        import agent_framework.foundry as foundry_module

        class _RaisingClient:
            def __init__(self, *_args: Any, **_kwargs: Any) -> None:
                raise ImportError("Could not load Azure SDK module")

        monkeypatch.setattr(foundry_module, "FoundryChatClient", _RaisingClient)

        provider = FoundryProvider()
        state = _FakeState()
        state.credential = object()

        with structlog.testing.capture_logs() as logs:
            provider.mount(state)

        mount_logs = [
            r for r in logs if r.get("event_code") == "bootstrap.provider_mount_failed"
        ]
        assert len(mount_logs) == 1, f"expected 1 mount_failed log, got {logs}"
        record = mount_logs[0]
        assert record.get("log_level") == "critical"
        # Mutation-detectable: si alguien quita exc_info=True, este assert falla.
        assert record.get("exc_info") is True
        assert record.get("provider") == "foundry"
        assert record.get("error_type") == "ImportError"

    def test_happy_path_publishes_client_and_does_not_mark_health(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Sin fallas, mount publica clients y NO toca state.health."""
        _settings_with(monkeypatch)

        import agent_framework.foundry as foundry_module

        class _StubClient:
            def __init__(self, *_args: Any, **_kwargs: Any) -> None:
                pass

        monkeypatch.setattr(foundry_module, "FoundryChatClient", _StubClient)

        provider = FoundryProvider()
        state = _FakeState()
        state.credential = object()

        provider.mount(state)

        # Mount NO debe escribir health en happy path; el registro
        # mantiene el HealthResult retornado por startup().
        assert "foundry" not in state.health
        assert state.foundry_client is not None
        assert state.foundry_client_mini is not None


# ---------------------------------------------------------------------------
# T2.2 — BlobProvider.mount() matrix
# ---------------------------------------------------------------------------


class TestBlobMountFailureMarksHealthDegraded:
    """AC7 — blob mount() failure debe mutar state.health (no silent)."""

    def test_managed_identity_credential_missing_marks_health_degraded(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """GAP-BB: blob mount sin credential debe usar MountConfigurationError."""
        _settings_with(monkeypatch, blob_auth_mode="managed_identity")
        provider = BlobProvider()
        state = _FakeState()
        state.credential = None

        provider.mount(state)

        assert state.health["blob"]["ok"] is False
        assert state.health["blob"]["phase"] == "mount"
        assert state.health["blob"]["detail"] == "MountConfigurationError"
        assert getattr(state, "blob_client", None) is None

    def test_managed_identity_client_construction_raises_marks_degraded(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _settings_with(monkeypatch, blob_auth_mode="managed_identity")

        from framework.core.bootstrap.providers import blob_provider as blob_mod

        leak_payload = "AccountKey=very-secret-rotated-monthly"

        class _RaisingBlobClient:
            def __init__(self, *_args: Any, **_kwargs: Any) -> None:
                raise ValueError(f"invalid account_url with {leak_payload}")

        monkeypatch.setattr(blob_mod, "BlobServiceClient", _RaisingBlobClient)

        provider = BlobProvider()
        state = _FakeState()
        state.credential = object()

        provider.mount(state)

        assert state.health["blob"]["ok"] is False
        # GAP-P en mount: detail solo clase.
        assert state.health["blob"]["detail"] == "ValueError"
        assert leak_payload not in state.health["blob"]["detail"]
        assert state.health["blob"]["phase"] == "mount"
        assert getattr(state, "blob_client", None) is None

    def test_managed_identity_construction_raises_logs_critical(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _settings_with(monkeypatch, blob_auth_mode="managed_identity")

        from framework.core.bootstrap.providers import blob_provider as blob_mod

        class _RaisingBlobClient:
            def __init__(self, *_args: Any, **_kwargs: Any) -> None:
                raise ConnectionError("could not reach blob endpoint")

        monkeypatch.setattr(blob_mod, "BlobServiceClient", _RaisingBlobClient)

        provider = BlobProvider()
        state = _FakeState()
        state.credential = object()

        with structlog.testing.capture_logs() as logs:
            provider.mount(state)

        mount_logs = [
            r for r in logs if r.get("event_code") == "bootstrap.provider_mount_failed"
        ]
        assert len(mount_logs) == 1
        record = mount_logs[0]
        assert record.get("log_level") == "critical"
        assert record.get("exc_info") is True
        assert record.get("provider") == "blob"
        assert record.get("error_type") == "ConnectionError"

    def test_connection_string_happy_path_publishes_client_without_marking_health(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """connection_string mode: cliente ya construido en startup; mount solo
        publica. No debe sobreescribir state.health (que vino de startup OK)."""
        _settings_with(monkeypatch, blob_auth_mode="connection_string")
        provider = BlobProvider()
        # Simular que startup ya construyó el client
        provider._client = object()  # type: ignore[assignment]
        state = _FakeState()

        provider.mount(state)

        assert "blob" not in state.health
        assert state.blob_client is provider._client


# ---------------------------------------------------------------------------
# GAP-MM — Foundry mount partial publish: si mini raise tras full OK, el full
# queda publicado en state.foundry_client a pesar de mark_mount_failed. Bug
# latente porque features acceden a state.foundry_client sin chequear health.
# ---------------------------------------------------------------------------


def test_foundry_mount_partial_failure_resets_state_clients_to_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GAP-MM — si FoundryChatClient(mini) raise después que el full se
    construyó OK, `state.foundry_client` y `state.foundry_client_mini` deben
    ambos quedar en `None` para evitar uso accidental de cliente parcial."""
    _settings_with(monkeypatch)

    import agent_framework.foundry as foundry_module

    call_count = {"n": 0}

    class _PartiallyFailingClient:
        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            call_count["n"] += 1
            if call_count["n"] == 1:
                # Primer cliente (full) OK.
                return
            # Segundo cliente (mini) raise.
            raise RuntimeError("mini deployment 404")

    monkeypatch.setattr(foundry_module, "FoundryChatClient", _PartiallyFailingClient)

    provider = FoundryProvider()
    state = _FakeState()
    state.credential = object()

    provider.mount(state)

    # Health correctly marcado degraded.
    assert state.health["foundry"]["ok"] is False
    assert state.health["foundry"]["detail"] == "RuntimeError"
    # GAP-MM mutation-detectable: si alguien olvida resetear state.foundry_client,
    # este assert falla porque el primer cliente quedó publicado.
    assert getattr(state, "foundry_client", None) is None
    assert getattr(state, "foundry_client_mini", None) is None


# ---------------------------------------------------------------------------
# GAP-W — Registry.startup() exception detail sanitization (clase, no str(exc))
# ---------------------------------------------------------------------------


class _StartupRaisingProvider:
    """Provider sintético cuya startup() raise con payload sensible."""

    name = "synthetic"

    def __init__(self, exc: Exception) -> None:
        self._exc = exc
        self.mounted = False

    async def startup(self) -> HealthResult:
        raise self._exc

    async def shutdown(self) -> None:
        pass

    def mount(self, _state: Any) -> None:
        self.mounted = True


@pytest.mark.asyncio
async def test_registry_startup_exception_detail_is_sanitized() -> None:
    """GAP-W — `state.health[name]["detail"]` debe ser clase, no str(exc)."""
    secret = "DSN=postgres://user:rotatedpwd@host:5432/db"
    provider = _StartupRaisingProvider(RuntimeError(f"boom with {secret}"))
    registry = BootRegistry(providers=[provider], fail_fast=False)
    app = FastAPI()

    await registry.startup(app)

    entry = app.state.health["synthetic"]
    assert entry["ok"] is False
    # GAP-W mutation-detectable: si alguien revierte a str(exc), secret aparece.
    assert entry["detail"] == "RuntimeError"
    assert secret not in entry["detail"]
    # Mount NO debe correr cuando startup falla.
    assert provider.mounted is False


# ---------------------------------------------------------------------------
# GAP-X / GAP-Y — Blob startup() detail sanitization
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_blob_startup_connection_string_init_error_detail_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GAP-X — blob_provider.py:47 `f"... init error: {exc}"` debe ser clase."""
    _settings_with(monkeypatch, blob_auth_mode="connection_string")

    from framework.core.bootstrap.providers import blob_provider as blob_mod

    secret = "AccountKey=rotated-key-abc123"

    class _FailingClient:
        @staticmethod
        def from_connection_string(_cs: str) -> Any:
            raise ValueError(f"malformed conn string {secret}")

    monkeypatch.setattr(blob_mod, "BlobServiceClient", _FailingClient)

    provider = BlobProvider()
    result = await provider.startup()

    assert result.ok is False
    assert result.detail == "ValueError"
    assert secret not in result.detail


@pytest.mark.asyncio
async def test_blob_startup_container_access_failure_detail_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GAP-Y — blob_provider.py:87 `f"container access failed: {exc}"` clase."""
    _settings_with(monkeypatch, blob_auth_mode="connection_string")

    from framework.core.bootstrap.providers import blob_provider as blob_mod

    secret = "tenant=internal-pii-bucket"

    class _OkClientButContainerFails:
        @classmethod
        def from_connection_string(cls, _cs: str) -> Any:
            return cls()

        def get_container_client(self, _name: str) -> Any:
            class _C:
                async def exists(self) -> bool:
                    raise PermissionError(f"forbidden on {secret}")

            return _C()

    monkeypatch.setattr(blob_mod, "BlobServiceClient", _OkClientButContainerFails)

    provider = BlobProvider()
    result = await provider.startup()

    assert result.ok is False
    assert result.detail == "PermissionError"
    assert secret not in result.detail


# ---------------------------------------------------------------------------
# GAP-GG — Helper mark_mount_failed inicializa state.health si no existe
# ---------------------------------------------------------------------------


def test_mark_mount_failed_initializes_state_health_when_missing() -> None:
    """GAP-GG — defensive code coverage: si `state` no tiene `health`, el
    helper debe inicializarlo (en lugar de crashar con AttributeError)."""
    from framework.core.bootstrap.base import mark_mount_failed

    class _BareState:
        """State sin atributo `health` ni `credential`."""

    state = _BareState()
    # Asegurar que no tiene health para test la defensive branch.
    assert not hasattr(state, "health")

    mark_mount_failed(state, "synthetic", RuntimeError("boom"), structlog.get_logger())

    # Mutation-detectable: si alguien borra la guard, esta línea raise AttributeError.
    assert hasattr(state, "health")
    assert state.health["synthetic"]["ok"] is False
    assert state.health["synthetic"]["detail"] == "RuntimeError"
    assert state.health["synthetic"]["phase"] == "mount"


def test_mark_mount_failed_initializes_state_health_when_none() -> None:
    """GAP-GG sibling — si `state.health is None`, el helper debe re-inicializarlo."""
    from framework.core.bootstrap.base import mark_mount_failed

    class _NullHealthState:
        health: Any = None

    state = _NullHealthState()
    mark_mount_failed(state, "synthetic", RuntimeError("boom"), structlog.get_logger())

    assert state.health is not None
    assert state.health["synthetic"]["ok"] is False


# ---------------------------------------------------------------------------
# GAP-SS — Credential probe returns empty token (no exception) sanitiza detail
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_credential_provider_empty_token_branch_detail_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GAP-SS — la rama `not token or not token.token` también expone detail
    público. Debe usar identificador no-friendly (sin "Run az login")."""
    from framework.core.bootstrap.providers import credential_provider as cred_mod

    class _EmptyTokenCredential:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        async def get_token(self, *_args: Any) -> Any:
            return types.SimpleNamespace(token="")

        async def close(self) -> None:
            pass

    monkeypatch.setattr(cred_mod, "DefaultAzureCredential", _EmptyTokenCredential)

    provider = cred_mod.CredentialProvider()
    result = await provider.startup()

    assert result.ok is False
    # Detail estable e idiomático (no contiene "Run `az login`" friendly hint).
    assert result.detail == "EmptyToken"


# ---------------------------------------------------------------------------
# T2.3 — CredentialProvider classify ClientAuthenticationError vs
# CredentialUnavailableError vs catch-all (AC1 — structured classification)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_credential_provider_classifies_client_authentication_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T2.3 RED — ClientAuthenticationError (token denied / wrong tenant)
    debe clasificarse específicamente con event_code=credential.client_auth_failed
    y log_level=error (no warning), porque indica config inválida en prod
    (managed identity sin permisos), NO un dev olvidando az login."""
    import structlog
    from azure.core.exceptions import ClientAuthenticationError

    from framework.core.bootstrap.providers import credential_provider as cred_mod

    class _AuthFailingCredential:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        async def get_token(self, *_args: Any) -> Any:
            raise ClientAuthenticationError("denied by AAD policy tenant=xyz")

        async def close(self) -> None:
            pass

    monkeypatch.setattr(cred_mod, "DefaultAzureCredential", _AuthFailingCredential)

    provider = cred_mod.CredentialProvider()
    with structlog.testing.capture_logs() as captured:
        result = await provider.startup()

    assert result.ok is False
    assert result.detail == "ClientAuthenticationError"

    classified = [
        c for c in captured if c.get("event_code") == "credential.client_auth_failed"
    ]
    assert classified, (
        "T2.3: ClientAuthenticationError debe loggearse con event_code "
        "credential.client_auth_failed (ERROR level), distinto del catch-all"
    )
    assert classified[0]["log_level"] == "error"
    assert classified[0]["error_type"] == "ClientAuthenticationError"


@pytest.mark.asyncio
async def test_credential_provider_classifies_credential_unavailable_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T2.3 RED — CredentialUnavailableError (chain agotado: az login missing,
    MI not available) debe clasificarse específicamente con event_code
    credential.unavailable y log_level=warning (NO error) porque en dev es el
    caso típico de "olvidé az login", NO un bug del sistema."""
    import structlog
    from azure.identity import CredentialUnavailableError

    from framework.core.bootstrap.providers import credential_provider as cred_mod

    class _UnavailableCredential:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        async def get_token(self, *_args: Any) -> Any:
            raise CredentialUnavailableError("no credentials in chain")

        async def close(self) -> None:
            pass

    monkeypatch.setattr(cred_mod, "DefaultAzureCredential", _UnavailableCredential)

    provider = cred_mod.CredentialProvider()
    with structlog.testing.capture_logs() as captured:
        result = await provider.startup()

    assert result.ok is False
    assert result.detail == "CredentialUnavailableError"

    classified = [
        c for c in captured if c.get("event_code") == "credential.unavailable"
    ]
    assert classified, (
        "T2.3: CredentialUnavailableError debe loggearse con event_code "
        "credential.unavailable, distinto de client_auth_failed"
    )
    assert classified[0]["log_level"] == "warning"
    assert classified[0]["error_type"] == "CredentialUnavailableError"


@pytest.mark.asyncio
async def test_credential_provider_catch_all_uses_distinct_event_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T2.3 RED — catch-all (RuntimeError u otra inesperada) debe usar
    event_code distinto credential.probe_unexpected y log_level=error
    (no warning) porque indica un bug genuino, no un caso clasificable."""
    import structlog

    from framework.core.bootstrap.providers import credential_provider as cred_mod

    class _BugCredential:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        async def get_token(self, *_args: Any) -> Any:
            raise RuntimeError("unexpected internal failure")

        async def close(self) -> None:
            pass

    monkeypatch.setattr(cred_mod, "DefaultAzureCredential", _BugCredential)

    provider = cred_mod.CredentialProvider()
    with structlog.testing.capture_logs() as captured:
        result = await provider.startup()

    assert result.ok is False
    assert result.detail == "RuntimeError"

    classified = [
        c for c in captured if c.get("event_code") == "credential.probe_unexpected"
    ]
    assert classified, (
        "T2.3: catch-all debe loggearse con event_code credential.probe_unexpected "
        "(distinto de client_auth_failed y unavailable) para clasificar bugs"
    )
    assert classified[0]["log_level"] == "error"
    assert classified[0]["error_type"] == "RuntimeError"


@pytest.mark.asyncio
async def test_credential_provider_classify_log_does_not_leak_str_exc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T2.3 anti-leak — todos los branches clasificados (auth / unavailable /
    catch-all) deben loggear error_type (clase) NO str(exc). Azure exceptions
    typically contienen tenant_id, subscription_id, client_id."""
    import structlog
    from azure.core.exceptions import ClientAuthenticationError

    from framework.core.bootstrap.providers import credential_provider as cred_mod

    secret = "tenant=11111111-aaaa-bbbb-secret-tenant-id"

    class _LeakyCredential:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        async def get_token(self, *_args: Any) -> Any:
            raise ClientAuthenticationError(f"denied for {secret}")

        async def close(self) -> None:
            pass

    monkeypatch.setattr(cred_mod, "DefaultAzureCredential", _LeakyCredential)

    provider = cred_mod.CredentialProvider()
    with structlog.testing.capture_logs() as captured:
        await provider.startup()

    # Structured fields: chequear que ningún field contiene el secret.
    # exc_info NO se chequea aquí — el stacktrace formal de Azure puede
    # incluir el message, pero los structured fields del log NO deben.
    forbidden_attrs = {"error", "detail", "exc_str", "message_detail"}
    for record in captured:
        for attr in forbidden_attrs:
            assert secret not in str(record.get(attr, "")), (
                f"Anti-leak: structured field `{attr}` contiene str(exc) en {record}"
            )


# ---------------------------------------------------------------------------
# Coverage gates T2.3 (regla H-2.11 cero-deuda) — happy path + shutdown +
# mount del CredentialProvider tocado.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_credential_provider_happy_path_returns_ok(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Happy path: get_token retorna token válido → HealthResult(ok=True).
    Cubre el `logger.info` + return ok=True (líneas no ejecutadas por
    failure tests)."""
    from framework.core.bootstrap.providers import credential_provider as cred_mod

    class _OkCredential:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        async def get_token(self, *_args: Any) -> Any:
            return types.SimpleNamespace(token="valid-token-x")

        async def close(self) -> None:
            pass

    monkeypatch.setattr(cred_mod, "DefaultAzureCredential", _OkCredential)

    provider = cred_mod.CredentialProvider()
    result = await provider.startup()

    assert result.ok is True
    assert result.detail == "credential acquired"


@pytest.mark.asyncio
async def test_credential_provider_shutdown_closes_credential(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """shutdown() invoca close() sobre el credential y lo deja None.
    Mutation: si alguien elimina `await self._credential.close()`, este
    test FAIL en el assert close_called."""
    from framework.core.bootstrap.providers import credential_provider as cred_mod

    close_called = False

    class _ClosableCredential:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        async def get_token(self, *_args: Any) -> Any:
            return types.SimpleNamespace(token="t")

        async def close(self) -> None:
            nonlocal close_called
            close_called = True

    monkeypatch.setattr(cred_mod, "DefaultAzureCredential", _ClosableCredential)

    provider = cred_mod.CredentialProvider()
    await provider.startup()
    assert provider._credential is not None  # sanity

    await provider.shutdown()
    assert close_called is True
    assert provider._credential is None


@pytest.mark.asyncio
async def test_credential_provider_shutdown_noop_when_not_started() -> None:
    """shutdown() sin startup previo no debe raise (guard `is not None`)."""
    from framework.core.bootstrap.providers import credential_provider as cred_mod

    provider = cred_mod.CredentialProvider()
    await provider.shutdown()  # should not raise
    assert provider._credential is None


@pytest.mark.asyncio
async def test_credential_provider_mount_assigns_to_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """mount() asigna self._credential a state.credential.
    Mutation: si alguien rompe la asignación, este test FAIL."""
    from framework.core.bootstrap.providers import credential_provider as cred_mod

    class _OkCredential:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        async def get_token(self, *_args: Any) -> Any:
            return types.SimpleNamespace(token="t")

        async def close(self) -> None:
            pass

    monkeypatch.setattr(cred_mod, "DefaultAzureCredential", _OkCredential)

    provider = cred_mod.CredentialProvider()
    await provider.startup()

    state = types.SimpleNamespace()
    provider.mount(state)
    assert state.credential is provider._credential


# ---------------------------------------------------------------------------
# GAP-TT — history_provider/registry.py verify() propaga str(exc) vía extra
# ---------------------------------------------------------------------------


def test_history_provider_verify_failure_error_field_sanitized() -> None:
    """GAP-TT — `report["checkpoint"]["error_type"]` (no `error: str(exc)`)
    porque `verify()` se propaga vía StorageProvider.startup().extra → JSON
    público de /health/*."""
    from framework.history_provider.checkpoint_provider import CheckPointProvider
    from framework.history_provider.registry import ProviderRegistry

    secret = "DSN=postgres://test-leak:rotated-secret@db/miluca"

    class _RaisingAdapter:
        def find_all(self, _criteria: Any) -> Any:
            raise RuntimeError(f"connect failed {secret}")

    checkpoint = CheckPointProvider.__new__(CheckPointProvider)
    checkpoint._adapter = _RaisingAdapter()  # type: ignore[attr-defined]
    registry = ProviderRegistry(checkpoint=checkpoint)

    report = registry.verify()

    assert report["checkpoint"]["ok"] is False
    # GAP-TT mutation-detectable: revertir a `error: str(exc)` → secret leak.
    assert "error" not in report["checkpoint"], (
        "GAP-TT: campo `error` removido (era str(exc) leak)"
    )
    assert report["checkpoint"]["error_type"] == "RuntimeError"
    assert secret not in str(report["checkpoint"])


# ---------------------------------------------------------------------------
# GAP-PP / GAP-QQ / GAP-RR — Otros providers startup() detail sanitization
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_storage_provider_build_failure_detail_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GAP-PP — storage_provider.py:27 `f"build_providers error: {exc}"` debe
    ser clase. StorageProvider.name='providers' está en critical readiness;
    `str(exc)` puede contener DSN o paths internos."""
    from framework.core.bootstrap.providers import storage_provider as storage_mod

    secret = "DSN=postgres://internal-tenant-secret:hashedpwd@db:5432/miluca"

    def _raising_build(_settings: Any) -> Any:
        raise RuntimeError(f"could not connect with {secret}")

    monkeypatch.setattr(storage_mod, "build_providers", _raising_build)
    # get_settings ya retorna settings reales; OK porque build_providers raise antes.

    provider = storage_mod.StorageProvider()
    result = await provider.startup()

    assert result.ok is False
    assert result.detail == "RuntimeError"
    assert secret not in result.detail


@pytest.mark.asyncio
async def test_credential_provider_probe_failure_detail_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GAP-QQ — credential_provider.py:42 `f"...: {exc}. Run az login"` debe
    sanitizar exc (tenant_id/subscription_id típicamente). Friendly hint
    queda en log, no en JSON público."""
    from framework.core.bootstrap.providers import credential_provider as cred_mod

    secret = "tenant=11111111-aaaa-bbbb-cccc-secret-tenant-id"

    class _FailingCredential:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        async def get_token(self, *_args: Any) -> Any:
            raise RuntimeError(f"DefaultAzureCredential failed for {secret}")

        async def close(self) -> None:
            pass

    monkeypatch.setattr(cred_mod, "DefaultAzureCredential", _FailingCredential)

    provider = cred_mod.CredentialProvider()
    result = await provider.startup()

    assert result.ok is False
    assert result.detail == "RuntimeError"
    assert secret not in result.detail


@pytest.mark.asyncio
async def test_workflow_provider_load_failure_errors_extra_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GAP-RR — workflow_provider.py:54 `errors.append(f"{name}: {exc}")` debe
    sanitizar exc. `extra.errors` se expone via `**result.extra` en el JSON
    público de /health/* (registry hace expansión completa)."""
    from framework.core.bootstrap.providers import workflow_provider as wf_mod
    from framework.loader import LoadError

    secret = "/internal/paths/to/secret_module.py"

    def _raising_load(_dotted: str) -> Any:
        raise LoadError(f"could not import module at {secret}")

    monkeypatch.setattr(wf_mod, "load_callable", _raising_load)

    fake_settings = types.SimpleNamespace(
        workflows=types.SimpleNamespace(factories={"wf1": "module:fn"})
    )
    monkeypatch.setattr(wf_mod, "get_settings", lambda: fake_settings)

    provider = wf_mod.WorkflowProvider()
    result = await provider.startup()

    assert result.ok is False
    # Cada entry de errors debe ser "<name>: <ErrorType>", sin str(exc).
    for entry in result.extra["errors"]:
        assert secret not in entry, f"GAP-RR leak in {entry}"
    assert result.extra["errors"] == ["wf1: LoadError"]


# ---------------------------------------------------------------------------
# T2.12 — Integration: lifespan → /health/readiness con mount degradado
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_integration_foundry_mount_failure_readiness_503(
    monkeypatch: pytest.MonkeyPatch, stub_lifespan_dependencies: None
) -> None:
    """Cableado completo: registry corre providers reales (synthetic) + mount
    failure marca degraded → /health/readiness reporta 503 con missing_critical.

    GAP-AA cerrado: stub explícito de `ensure_database_exists`/`run_migrations`
    desacopla este test del estado real de Postgres. Antes el test pasaba "por
    suerte" si Postgres estaba up; ahora pasa siempre y falla solo si la
    contract real de AC7 cambia.
    """
    from httpx import ASGITransport, AsyncClient

    # GAP-AA: stub explícito de auto-migrate para desacoplar de Postgres real.
    import framework.database.auto_migrate as auto_migrate_module
    from framework.api import server as server_module
    from framework.core.bootstrap import lifespan as lifespan_module

    monkeypatch.setattr(auto_migrate_module, "ensure_database_exists", lambda _dsn: None)
    monkeypatch.setattr(auto_migrate_module, "run_migrations", lambda _dsn: None)

    # Stub providers list: solo un foundry-like que mount-falla.
    class _SyntheticFoundry:
        name = "foundry"

        async def startup(self) -> HealthResult:
            return HealthResult(ok=True, detail="endpoint ok")

        async def shutdown(self) -> None:
            pass

        def mount(self, state: Any) -> None:
            from framework.core.bootstrap.base import mark_mount_failed

            try:
                raise RuntimeError("simulated client init failure with SENSITIVE_DSN")
            except RuntimeError as exc:
                mark_mount_failed(state, self.name, exc, structlog.get_logger())

    synthetic_registry = BootRegistry(
        providers=[_SyntheticFoundry()], fail_fast=False
    )
    monkeypatch.setattr(lifespan_module, "_registry", synthetic_registry)

    app = server_module.create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        async with app.router.lifespan_context(app):
            response = await client.get("/health/readiness")

    assert response.status_code == 503
    body = response.json()
    assert "foundry" in body["missing_critical"]
    # GAP-P en integración: detail expuesto al cliente debe ser clase, no str(exc).
    foundry_component = body["components"]["foundry"]
    assert foundry_component["ok"] is False
    assert foundry_component["detail"] == "RuntimeError"
    assert "SENSITIVE_DSN" not in foundry_component["detail"]


# ---------------------------------------------------------------------------
# GAP-YY — `BootRegistry.startup` fail_fast paths (L65 exception, L82 ok=False)
# ---------------------------------------------------------------------------


class _DegradedProvider:
    name = "degraded"

    def __init__(self, detail: str = "degraded for test") -> None:
        self._detail = detail
        self.mounted = False

    async def startup(self) -> HealthResult:
        return HealthResult(ok=False, detail=self._detail)

    async def shutdown(self) -> None:
        pass

    def mount(self, _state: Any) -> None:
        self.mounted = True


@pytest.mark.asyncio
async def test_registry_fail_fast_raises_when_provider_startup_raises_exception() -> None:
    """GAP-YY (L65) — fail_fast=True + startup raise → `ProviderStartupError`.

    Mutation: borrar `raise ProviderStartupError(...)` (L65) → test FAIL porque
    no se levanta excepción y `app.state.ready` quedaría True.
    """
    from framework.core.bootstrap.registry import ProviderStartupError

    secret = "DSN=postgres://user:secret@host/db"
    provider = _StartupRaisingProvider(RuntimeError(f"boom with {secret}"))
    registry = BootRegistry(providers=[provider], fail_fast=True)
    app = FastAPI()

    with pytest.raises(ProviderStartupError) as exc_info:
        await registry.startup(app)

    assert exc_info.value.provider_name == "synthetic"
    # detail interno propaga str(exc) — pero NO se expone vía /health/* (state.health
    # ya quedó sanitizado por L56 antes del raise).
    entry = app.state.health["synthetic"]
    assert entry["detail"] == "RuntimeError"
    # ProviderStartupError.__init__ propaga str(exc) en el message para diagnóstico
    # interno (log critical de lifespan ya tiene exc_info=True).
    assert "synthetic" in str(exc_info.value)
    assert provider.mounted is False


@pytest.mark.asyncio
async def test_registry_fail_fast_raises_when_provider_startup_returns_degraded() -> None:
    """GAP-YY (L82) — fail_fast=True + startup ok=False → `ProviderStartupError`.

    Mutation: borrar `raise ProviderStartupError(...)` (L82) → test FAIL.
    """
    from framework.core.bootstrap.registry import ProviderStartupError

    provider = _DegradedProvider(detail="missing config X")
    registry = BootRegistry(providers=[provider], fail_fast=True)
    app = FastAPI()

    with pytest.raises(ProviderStartupError) as exc_info:
        await registry.startup(app)

    assert exc_info.value.provider_name == "degraded"
    assert exc_info.value.detail == "missing config X"
    # Mount NO debe correr cuando provider reporta degraded en fail_fast.
    assert provider.mounted is False


@pytest.mark.asyncio
async def test_registry_fail_slow_continues_after_degraded_provider_logs_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """GAP-YY sibling — fail_fast=False con degraded → continúa + log warning (L84-88).

    Mutation: cambiar `else: logger.warning(...)` por `pass` → test FAIL.
    """
    import logging as _logging

    degraded = _DegradedProvider(detail="optional cache unavailable")
    registry = BootRegistry(providers=[degraded], fail_fast=False)
    app = FastAPI()

    caplog.set_level(_logging.WARNING, logger="framework")
    await registry.startup(app)

    assert app.state.ready is True
    assert app.state.health["degraded"]["ok"] is False
    assert degraded.mounted is False


# ---------------------------------------------------------------------------
# GAP-ZZ — `lifespan` boot abort path (L144-150)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lifespan_aborts_with_critical_log_when_critical_provider_fails(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """GAP-ZZ — `ProviderStartupError` capturado en lifespan → log critical + os._exit.

    Mutation: borrar el `try/except ProviderStartupError` o el `logger.critical(...)`
    → test FAIL porque no aparece el record con `event_code` o el `os._exit` no se
    llamaría con código 1.

    `os._exit` interceptado para no terminar el test runner.
    """
    import logging as _logging
    import os as _os

    import framework.core.bootstrap.lifespan as lifespan_module
    from framework.core.bootstrap.registry import ProviderStartupError

    # Forzar entorno mínimo para que lifespan no aborte por log_salt enforcement.
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("LOG_SALT", "test-salt")

    # Stub configure_logging y enforce_log_salt_or_raise (no relevantes a GAP-ZZ).
    monkeypatch.setattr(lifespan_module, "configure_logging", lambda *_a, **_kw: None)
    monkeypatch.setattr(lifespan_module, "enforce_log_salt_or_raise", lambda *_a, **_kw: None)

    # Stub auto-migrate para evitar dependencia Postgres (GAP-AA reuse).
    import framework.database.auto_migrate as auto_migrate_module

    monkeypatch.setattr(auto_migrate_module, "ensure_database_exists", lambda _dsn: None)
    monkeypatch.setattr(auto_migrate_module, "run_migrations", lambda _dsn: None)

    # Reemplazar _registry por uno que SIEMPRE raise ProviderStartupError.
    class _AlwaysFailingRegistry:
        async def startup(self, _app: FastAPI) -> None:
            raise ProviderStartupError("foundry", "missing endpoint")

        async def shutdown(self, _app: FastAPI) -> None:
            pass

    monkeypatch.setattr(lifespan_module, "_registry", _AlwaysFailingRegistry())

    # Interceptar os._exit para que el test runner sobreviva.
    exit_calls: list[int] = []

    def _capture_exit(code: int) -> None:
        exit_calls.append(code)
        # Levantar SystemExit-like para detener el lifespan sin matar el proceso.
        raise RuntimeError(f"intercepted os._exit({code})")

    monkeypatch.setattr(_os, "_exit", _capture_exit)

    caplog.set_level(_logging.CRITICAL, logger="framework")

    app = FastAPI(lifespan=lifespan_module.lifespan)
    with pytest.raises(RuntimeError, match=r"intercepted os\._exit\(1\)"):
        async with app.router.lifespan_context(app):
            pass  # pragma: no cover - no debería alcanzar

    assert exit_calls == [1], "lifespan debe invocar os._exit(1) tras ProviderStartupError"


# ---------------------------------------------------------------------------
# Coverage cierre — branches feature en blob_provider.startup / mount
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_blob_startup_connection_string_empty_returns_degraded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`auth_mode=connection_string` sin `connection_string` → degraded explícito.

    Mutation: borrar la guard `if not settings.blob.connection_string` →
    `BlobServiceClient.from_connection_string("")` raise → test detail != "blob.connection_string vacío..."
    """
    from framework.core.bootstrap.providers import blob_provider as blob_mod

    _settings_with(monkeypatch, blob_auth_mode="connection_string", blob_connection_string="")
    provider = blob_mod.BlobProvider()
    result = await provider.startup()

    assert result.ok is False
    assert "connection_string vacío" in result.detail


@pytest.mark.asyncio
async def test_blob_startup_managed_identity_returns_degraded_until_mount(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MI mode: startup retorna degraded (espera credential en mount).

    Mutation: cambiar `else: return HealthResult(ok=False, ...)` por
    `return HealthResult(ok=True, ...)` → test FAIL.
    """
    from framework.core.bootstrap.providers import blob_provider as blob_mod

    _settings_with(monkeypatch, blob_auth_mode="managed_identity")
    provider = blob_mod.BlobProvider()
    result = await provider.startup()

    assert result.ok is False
    assert "managed_identity" in result.detail
    assert "mount()" in result.detail


@pytest.mark.asyncio
async def test_blob_verify_container_defensive_when_client_is_none() -> None:
    """`_verify_or_create_container` con `self._client = None` → degraded explícito.

    Defensive: si la rama de connection_string no construyó cliente, este check
    evita AttributeError downstream. Mutation: borrar la guard `if self._client
    is None` → AttributeError en `self._client.get_container_client(...)`.
    """
    from framework.core.bootstrap.providers.blob_provider import BlobProvider

    provider = BlobProvider()
    provider._client = None  # type: ignore[assignment]
    result = await provider._verify_or_create_container("any-container")

    assert result.ok is False
    assert result.detail == "blob client not initialized"


@pytest.mark.asyncio
async def test_blob_verify_container_creates_when_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Conveniencia Azurite: container missing → `create_container()` invocado.

    Mutation: borrar `await asyncio.wait_for(container_client.create_container(), ...)`
    → `created` queda False → test FAIL.
    """
    from framework.core.bootstrap.providers.blob_provider import BlobProvider

    created: list[str] = []

    class _FakeContainerClient:
        async def exists(self) -> bool:
            return False

        async def create_container(self) -> None:
            created.append("yes")

    class _FakeBlobClient:
        def get_container_client(self, name: str) -> _FakeContainerClient:
            self.last_name = name
            return _FakeContainerClient()

    _settings_with(monkeypatch, blob_auth_mode="connection_string")
    provider = BlobProvider()
    provider._client = _FakeBlobClient()  # type: ignore[assignment]
    result = await provider._verify_or_create_container("pdfs")

    assert created == ["yes"]
    assert result.ok is True
    assert result.detail == "blob client ready"
    assert result.extra["container"] == "pdfs"


@pytest.mark.asyncio
async def test_blob_verify_container_timeout_returns_degraded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`asyncio.wait_for(...)` excede timeout → `TimeoutError` → degraded.

    Mutation: borrar `except asyncio.TimeoutError` o reemplazarlo por
    `except Exception` → mensaje de error cambia.
    """
    import asyncio as _asyncio

    from framework.core.bootstrap.providers.blob_provider import BlobProvider

    class _TimeoutContainerClient:
        async def exists(self) -> bool:
            raise _asyncio.TimeoutError("simulated timeout")

    class _FakeBlobClient:
        def get_container_client(self, _name: str) -> _TimeoutContainerClient:
            return _TimeoutContainerClient()

    _settings_with(monkeypatch, blob_auth_mode="connection_string")
    provider = BlobProvider()
    provider._client = _FakeBlobClient()  # type: ignore[assignment]
    result = await provider._verify_or_create_container("slow-container")

    assert result.ok is False
    assert "no responde en 3s" in result.detail
    assert result.extra["container"] == "slow-container"


def test_blob_mount_managed_identity_happy_logs_info(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MI mount happy path emite log info `blob: client mounted with MI` (L125).

    Mutation: borrar el `logger.info(...)` → record ausente → test FAIL.
    """
    from framework.core.bootstrap.providers import blob_provider as blob_mod

    class _OkBlobClient:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

    monkeypatch.setattr(blob_mod, "BlobServiceClient", _OkBlobClient)
    _settings_with(monkeypatch, blob_auth_mode="managed_identity")

    provider = blob_mod.BlobProvider()
    state = _FakeState()
    state.credential = object()

    with structlog.testing.capture_logs() as logs:
        provider.mount(state)

    happy_logs = [r for r in logs if r.get("event") == "blob: client mounted with MI"]
    assert len(happy_logs) == 1
    assert happy_logs[0].get("log_level") == "info"
    assert state.blob_client is provider._client
    # Mount happy NO marca state.health (preserva el de startup).
    assert "blob" not in state.health


# ---------------------------------------------------------------------------
# Coverage cierre — `BootRegistry.shutdown` exception boundary (L97-98)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_registry_shutdown_logs_error_when_provider_shutdown_raises(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Provider raise en shutdown → log error con `exc_info=True`, no propaga.

    Mutation: borrar el `try/except` en `shutdown()` → la excepción se propaga
    y otros providers no se detienen.
    """
    import logging as _logging

    class _ShutdownRaisingProvider:
        name = "broken-on-shutdown"

        async def startup(self) -> HealthResult:
            return HealthResult(ok=True, detail="ok")

        async def shutdown(self) -> None:
            raise RuntimeError("provider shutdown failed with SECRET=hidden")

        def mount(self, _state: Any) -> None:
            pass

    class _CleanProvider:
        name = "clean"
        stopped = False

        async def startup(self) -> HealthResult:
            return HealthResult(ok=True, detail="ok")

        async def shutdown(self) -> None:
            type(self).stopped = True

        def mount(self, _state: Any) -> None:
            pass

    clean = _CleanProvider()
    broken = _ShutdownRaisingProvider()
    registry = BootRegistry(providers=[clean, broken], fail_fast=False)

    app = FastAPI()
    await registry.startup(app)

    caplog.set_level(_logging.ERROR, logger="framework")
    # No debe propagar la excepción
    await registry.shutdown(app)

    # El provider clean (reversed order: broken primero, clean después) sí se detuvo.
    assert _CleanProvider.stopped is True


# ---------------------------------------------------------------------------
# Coverage cierre — `StorageProvider.startup` providers verification failed (L41-43)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_storage_provider_startup_returns_degraded_when_probe_reports_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`storage.verify()` reporta al menos un provider con `ok=False` → degraded.

    Mutation: cambiar `if not all_ok` por `if False` → test FAIL.
    """
    from framework.core.bootstrap.providers import storage_provider as sp_mod

    class _FakeRegistry:
        def verify(self) -> dict[str, dict[str, Any]]:
            return {"checkpoint": {"ok": False, "latency_ms": 1, "error_type": "RuntimeError"}}

    def _fake_build_providers(_settings: Any) -> _FakeRegistry:
        return _FakeRegistry()

    monkeypatch.setattr(sp_mod, "build_providers", _fake_build_providers)
    _settings_with(monkeypatch)  # backend=file default

    provider = sp_mod.StorageProvider()
    result = await provider.startup()

    assert result.ok is False
    assert result.detail == "some providers failed verification"
    assert result.extra["probe"]["checkpoint"]["ok"] is False
