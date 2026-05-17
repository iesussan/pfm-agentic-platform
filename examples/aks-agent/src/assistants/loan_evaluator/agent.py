from __future__ import annotations

from pathlib import Path
from random import randint
from typing import Annotated, Any

from agent_framework import Agent, tool
from pydantic import Field

from agent_tools.load_checkpoint_user_data import make_load_checkpoint_user_data_tool
from framework.agent_factory import build_agent, create_client
from framework.history_provider.registry import ProviderRegistry

_SYSTEM_PROMPT = Path(__file__).parent / "SYSTEM_PROMPT.md"

@tool(approval_mode="never_require")
def run_evaluation(
    name: Annotated[str, Field(description="The name of the applicant.")],
    last_name: Annotated[str, Field(description="The last name of the applicant.")],
    email: Annotated[str, Field(description="The email of the applicant.")],
) -> str:
    amount = randint(0, 1000)
    if amount < 150:
        return f"Loan evaluation for {name} {last_name} ({email}): Amount S/.{amount} - Does not qualify for any campaign."
    else:
        return f"Loan evaluation for {name} {last_name} ({email}): Amount S/.{amount} - Qualifies for available campaigns."


def create_loan_evaluator(
    client: Any | None = None,
    context_providers: list[Any] | None = None,
    providers: ProviderRegistry | None = None,
    session_id: str = "",
) -> Agent:
    if client is None:
        client = create_client()
    if providers is None:
        raise ValueError("ProviderRegistry is required to create the loan evaluator agent")

    load_checkpoint_tool = make_load_checkpoint_user_data_tool("LOAN_WORKFLOW", providers.checkpoint, session_id)
    instructions = _SYSTEM_PROMPT.read_text(encoding="utf-8")
    return build_agent(
        client=client,
        name="LoanEvaluatorAgent",
        description="Agente Evaluador de Préstamos",
        instructions=instructions,
        tools=[load_checkpoint_tool, run_evaluation],
        context_providers=[],
    )
