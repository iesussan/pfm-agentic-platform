"""PhaseRelayExecutor — sanitize multi-agent output before gate evaluation.

Converts an AgentExecutorResponse produced by a composite WorkflowAgent
(sub-workflow) into a single fresh AgentExecutorRequest so that downstream
AgentExecutor gates receive exactly one user-role message, avoiding the
consecutive-assistant-messages HTTP 400 from Azure AI Foundry Responses API.

    sub-workflow (WorkflowAgent)
        → AgentExecutorResponse(executor_id, agent_response, full_conversation)
    PhaseRelayExecutor
        → AgentExecutorRequest(messages=[Message(role="user", text=phase_output)])
    gate (AgentExecutor wrapping GovernanceAgent)
        → runs with clean single-message cache
"""
from __future__ import annotations

import logging

from agent_framework import (
    AgentExecutorRequest,
    AgentExecutorResponse,
    Executor,
    Message,
    WorkflowContext,
    handler,
)

logger = logging.getLogger(__name__)


class PhaseRelayExecutor(Executor):
    """Extract phase text from a sub-workflow response and re-emit as a user message.

    Designed to sit between a WorkflowAgent (sub-workflow) and an AgentExecutor
    (GovernanceAgent gate) in WorkflowBuilder.add_edge() chains.

    The handler receives AgentExecutorResponse because WorkflowBuilder wraps
    the sub-workflow's WorkflowAgent inside an AgentExecutor that emits
    AgentExecutorResponse downstream.
    """

    def __init__(self, relay_name: str, *, phase_message: str, **kwargs) -> None:
        super().__init__(relay_name, **kwargs)
        self._relay_name = relay_name
        self._phase_message = phase_message

    @handler
    async def relay(
        self,
        prior: AgentExecutorResponse,
        ctx: WorkflowContext[AgentExecutorRequest],
    ) -> None:
        phase_text = prior.agent_response.text
        logger.info(
            "[RELAY] %s → forwarding phase output (%d chars)",
            self._relay_name, len(phase_text),
        )
        logger.debug("[RELAY] %s content preview: %.200s", self._relay_name, phase_text)
        fresh_request = AgentExecutorRequest(
            messages=[Message("user", [self._phase_message])],
        )
        await ctx.send_message(fresh_request)
