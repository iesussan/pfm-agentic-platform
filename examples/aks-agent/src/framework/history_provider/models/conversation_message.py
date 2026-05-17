from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field


@dataclass
class MessageCriteria:
    """
    Parámetros de consulta para `find_all`.

    Attributes:
        limit       Cantidad máxima de registros a retornar (default 20).
        offset      Número de registros a omitir antes de comenzar (default 0).
        session_id  Filtro exacto por sesión (opcional y más común).
        user_email  Filtro exacto por email del propietario (opcional).
        role        Filtro exacto por rol del mensaje, p. ej. "user" / "assistant"
                    (opcional).
    """
    limit: int = 20
    offset: int = 0
    session_id: Optional[str] = field(default=None)
    role: Optional[str] = field(default=None)


# Alias para uso externo (routers usan ConversationCriteria)
ConversationCriteria = MessageCriteria


class ConversationMessage(BaseModel):
    """Mensaje individual dentro de una sesión de conversación."""

    message_id: str
    session_id: str
    role: str
    content: str
    metadata_: Optional[str] = None
    raw_response: dict
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def __repr__(self) -> str:
        return (
            f"Message(message_id={self.message_id!r}, "
            f"session_id={self.session_id!r}, "
            f"role={self.role!r})"
        )
