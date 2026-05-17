from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field


@dataclass
class SessionCriteria:
    limit: int = 20
    offset: int = 0
    user_email: Optional[str] = field(default=None)
    agent_id: Optional[str] = field(default=None)


class Session(BaseModel):

    agent_id: str
    session_id: Optional[str] = None
    session_title: str
    user_email: str
    serialized_state: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def __repr__(self) -> str:
        return (
            f"ChatSession(session_id={self.session_id!r}, "
            f"user_email={self.user_email!r}, "
            f"session_title={self.session_title!r})"
        )
