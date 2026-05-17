import asyncio
from typing import Any

from agent_framework import AgentSession, Message, SessionContext
from agent_framework import ContextProvider as BaseContextProvider

from framework.api.auth import CurrentUser
from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.models import UserPreferences, UserPreferencesCriteria
from framework.utils.logging import get_logger

logger = get_logger()


class ContextProvider(BaseContextProvider):
    def __init__(
        self,
        adapter: StorageAdapter[UserPreferences, UserPreferencesCriteria],
        current_user: CurrentUser | None = None,
    ) -> None:
        super().__init__("user-preferences")
        self._adapter = adapter
        self.current_user = current_user

    def find_all_preferences(self, current_user_email: str) -> list[UserPreferences]:
        page = self._adapter.find_all(UserPreferencesCriteria(user_email=current_user_email))
        logger.info("fetched user preferences", user=current_user_email, count=page.total)
        return page.data

    def save_preference(self, preference: UserPreferences) -> UserPreferences:
        self._adapter.save(preference)
        logger.info("saved user preference", user=preference.user_email, preference=preference.preference)
        return preference

    async def before_run(
        self,
        *,
        agent: Any,
        session: AgentSession,
        context: SessionContext,
        state: dict[str, Any],
    ) -> None:
        if self.current_user is not None:
            preferences_list = await asyncio.to_thread(
                self.find_all_preferences, self.current_user.email
            )
            context.extend_messages(self.source_id, [
                Message(
                    role="system",
                    contents=[self.current_user.default_context()]
                )]
            )
            for pref in preferences_list:
                logger.info("adding user preference to context", preference=pref.preference)
                context.extend_messages(self.source_id, [
                    Message(role="user", contents=[f"Considera esta preferencia del usuario para esta sesión: {pref.preference}"])
                ])

    async def after_run(
        self,
        *,
        agent: Any,
        session: AgentSession,
        context: SessionContext,
        state: dict[str, Any],
    ) -> None:
        logger.debug("context provider after_run", source_id=self.source_id)
