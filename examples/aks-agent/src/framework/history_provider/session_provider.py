from typing import Optional

from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.models import Page, Session, SessionCriteria


class SessionProvider:
    def __init__(self, adapter: StorageAdapter[Session, SessionCriteria]) -> None:
        self._adapter = adapter

    def find_by_id(self, session_id: str) -> Optional[Session]:
        return self._adapter.find_by_id(session_id)

    def find_all(self, criteria: SessionCriteria) -> Page[Session]:
        return self._adapter.find_all(criteria)

    def save(self, session: Session) -> Session:
        return self._adapter.save(session)

    def update_session(self, session_id: str, **kwargs) -> Optional[Session]:
        return self._adapter.update_by_id(session_id, **kwargs)
