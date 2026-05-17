from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field


@dataclass
class UserPreferencesCriteria:
    limit: int = 20
    offset: int = 0
    user_email: Optional[str] = field(default=None)


class UserPreferences(BaseModel):
    preference_id: str
    user_email: str
    preference: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
