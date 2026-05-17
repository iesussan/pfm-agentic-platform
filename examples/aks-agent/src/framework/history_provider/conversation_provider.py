import asyncio
import uuid
from collections.abc import Sequence
from typing import Any

from agent_framework import AgentSession, HistoryProvider, Message, SessionContext, SupportsAgentRun

from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.models import Page
from framework.history_provider.models.conversation_message import (
    ConversationMessage,
    MessageCriteria,
)
from framework.utils.logging import get_logger

logger = get_logger()

class ConversationProvider(HistoryProvider):
    def __init__(self, adapter: StorageAdapter[ConversationMessage, MessageCriteria]) -> None:
        super().__init__("db-history", load_messages=True)
        self._adapter = adapter
        logger.info("history provider initialized", source_id=self.source_id)

    def find_all(self, criteria: MessageCriteria) -> Page[ConversationMessage]:
        return self._adapter.find_all(criteria)

    def save_all(self, messages: list[ConversationMessage]) -> None:
        self._adapter.save_all(messages)

    _TOOL_CONTENT_TYPES = frozenset({
        "function_call", "function_result",
        "mcp_server_tool_call", "mcp_server_tool_result",
    })

    @staticmethod
    def _has_tool_contents(msg: Message) -> bool:
        """Return True if the message contains tool call/result content."""
        for c in (msg.contents or []):
            if hasattr(c, "type") and c.type in ConversationProvider._TOOL_CONTENT_TYPES:
                return True
        return False

    async def after_run(
        self,
        *,
        agent: SupportsAgentRun,
        session: AgentSession,
        context: SessionContext,
        state: dict[str, Any],
    ) -> None:
        """Store user/assistant text messages *and* tool result messages.

        Tool result messages are persisted so the ``list_messages`` API can
        enrich them with ``result_widget``.  They are filtered out in
        ``get_messages`` to avoid corrupting the agent's history context.
        """
        messages_to_store: list[Message] = []
        if self.store_inputs:
            messages_to_store.extend(context.input_messages)
        if self.store_outputs and context.response and context.response.messages:
            for msg in context.response.messages:
                # Text messages from user/assistant (original behaviour)
                if msg.role in ("user", "assistant", "system", "developer") and msg.text:
                    messages_to_store.append(msg)
                # Tool result messages (needed for result_widget in history)
                elif self._has_tool_contents(msg):
                    messages_to_store.append(msg)
        if messages_to_store:
            await self.save_messages(context.session_id, messages_to_store, state=state)

    async def get_messages(
        self,
        session_id: str | None,
        *,
        state: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> list[Message]:
        key = (state or {}).get("history_key", session_id or "default")
        logger.info(
            "get_messages called — session_id=%s, state=%s, resolved key=%s",
            session_id, state, key,
        )
        response = await asyncio.to_thread(self.find_all, MessageCriteria(session_id=key, limit=100))
        # Postgres adapter returns DESC (newest first); reverse to chronological for agent context.
        response.data.reverse()
        logger.info("get_messages returning %d messages for key=%s", len(response.data), key)
        # Exclude tool-only messages to avoid corrupting the agent's history context.
        result = []
        for row in response.data:
            msg = Message.from_dict(row.raw_response)
            if msg.role in ("user", "assistant", "system", "developer") and msg.text:
                result.append(msg)
        return result

    async def save_messages(
        self,
        session_id: str | None,
        messages: Sequence[Message],
        *,
        state: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        logger.info(
            "save_messages called — session_id=%s, num_messages=%d, state=%s",
            session_id, len(messages), state,
        )
        if not messages:
            logger.info("save_messages: no messages to save, returning early")
            return

        if state is not None:
            key = state.setdefault("history_key", session_id or "default")
        else:
            key = session_id or "default"

        logger.info("save_messages: persisting %d messages with key=%s", len(messages), key)
        entities = [self.message_to_entity(m, key) for m in messages]
        await asyncio.to_thread(self.save_all, entities)
        logger.info("save_messages: successfully persisted %d messages", len(messages))

    def message_to_entity(self, message: Message, session_id: str) -> ConversationMessage:
        """Convert a Message to a MessageModel for database persistence."""
        return ConversationMessage(
            message_id=message.message_id or str(uuid.uuid4()),
            session_id=session_id,
            role=message.role,
            content=message.text,
            metadata_="",
            raw_response=message.to_dict(),
        )
