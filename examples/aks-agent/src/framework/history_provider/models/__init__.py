from typing import Generic, TypeVar

from pydantic import BaseModel

from framework.history_provider.models.checkpoint import Checkpoint, CheckpointCriteria
from framework.history_provider.models.conversation_message import (
    ConversationCriteria,
    ConversationMessage,
    MessageCriteria,
)
from framework.history_provider.models.session import Session, SessionCriteria
from framework.history_provider.models.user_preferences import UserPreferences, UserPreferencesCriteria

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    data: list[T]
    total: int
    limit: int
    offset: int
    has_more: bool


__all__ = [
    "Session",
    "SessionCriteria",
    "ConversationMessage",
    "MessageCriteria",
    "ConversationCriteria",
    "UserPreferences",
    "UserPreferencesCriteria",
    "Checkpoint",
    "CheckpointCriteria",
    "Page",
]
