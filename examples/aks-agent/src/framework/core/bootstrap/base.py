"""Bootstrap contracts — BaseProvider ABC and HealthResult."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class HealthResult:
    """Outcome of a provider's ``startup()`` check."""

    ok: bool
    detail: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class BaseProvider(ABC):
    """Every bootstrap provider implements this contract.

    * ``startup()`` — acquire/verify the resource and return health status.
    * ``shutdown()`` — release the resource.
    * ``mount(state)`` — publish the resource on ``app.state`` so that
      FastAPI dependencies can access it.
    """

    name: str

    @abstractmethod
    async def startup(self) -> HealthResult: ...

    @abstractmethod
    async def shutdown(self) -> None: ...

    def mount(self, state: Any) -> None:  # noqa: B027
        """Publish resources to ``app.state``.  Override if needed."""
