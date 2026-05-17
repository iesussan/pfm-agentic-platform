"""Bootstrap contracts — BaseProvider ABC + HealthResult + helpers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class HealthResult:
    """Outcome del check ``startup()`` de un provider."""

    ok: bool
    detail: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class MountConfigurationError(RuntimeError):
    """Mount-time configuration prerequisite not satisfied.

    GAP-BB: distinto de ``RuntimeError`` genérico para que dashboards/alerts
    puedan distinguir "provider X mount falló porque su prerequisito (ej.
    credential) no estaba listo" vs "el cliente externo levantó RuntimeError
    durante la construcción".

    ``state.health[provider]["detail"]`` reportará ``"MountConfigurationError"``
    para el primer caso y la clase real del error (``"RuntimeError"``,
    ``"ImportError"``, ``"ConnectionError"``, ...) para el segundo.
    """


class BaseProvider(ABC):
    """Contrato que todo bootstrap provider implementa.

    * ``startup()`` — adquiere/verifica el recurso, retorna `HealthResult`.
    * ``shutdown()`` — libera el recurso.
    * ``mount(state)`` — publica el recurso en ``app.state`` para que las
      dependencias FastAPI lo accedan.
    """

    name: str

    @abstractmethod
    async def startup(self) -> HealthResult: ...

    @abstractmethod
    async def shutdown(self) -> None: ...

    def mount(self, state: Any) -> None:  # noqa: B027
        """Publica recursos en `app.state`. Override si el provider mount-ea algo."""


def mark_mount_failed(
    state: Any,
    provider_name: str,
    exc: BaseException,
    logger: Any,
) -> None:
    """AC7 — marca ``state.health[provider_name]`` como mount-failed.

    Cumple GAP-P/AC15: ``detail`` solo expone la clase del error (ej.
    ``"ImportError"``), nunca ``str(exc)``. El mensaje completo + stacktrace
    quedan en el log critical con ``exc_info=True`` (accesibles para App
    Insights, no para clientes de ``/health/readiness``).

    El log usa ``event_code="bootstrap.provider_mount_failed"`` para alertar
    en una sola consulta KQL. ``phase="mount"`` distingue degradación post-
    startup (provider OK pero cliente no construido) de fallo de startup.

    Parameters
    ----------
    state:
        ``FastAPI.state`` o sustituto (debe permitir ``hasattr``/``setattr``
        sobre ``health``).
    provider_name:
        Nombre canónico del provider (``"foundry"``, ``"blob"``, ...).
    exc:
        Excepción capturada en el boundary del provider.
    logger:
        ``structlog`` logger. Se pasa explícito para que el test pueda
        verificar el log con ``structlog.testing.capture_logs()`` sin
        depender del logger lazy del provider.
    """
    error_type = type(exc).__name__
    if not hasattr(state, "health") or state.health is None:
        state.health = {}
    state.health[provider_name] = {
        "ok": False,
        "detail": error_type,
        "phase": "mount",
    }
    logger.critical(
        "bootstrap: provider mount failed",
        event_code="bootstrap.provider_mount_failed",
        provider=provider_name,
        error_type=error_type,
        exc_info=True,
    )
