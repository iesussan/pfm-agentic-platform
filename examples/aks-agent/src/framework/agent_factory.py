from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_framework import InMemoryHistoryProvider, SkillsProvider
from agent_framework.foundry import FoundryChatClient

from framework.config import get_settings
from framework.utils.logging import get_logger

logger = get_logger(component="agent-factory")


def load_system_prompt(agent_dir: Path) -> str:
    """Load SYSTEM_PROMPT.md from the given agent directory."""
    return (agent_dir / "SYSTEM_PROMPT.md").read_text(encoding="utf-8")

def create_client(credential: Any = None) -> FoundryChatClient:
    """Create a FoundryChatClient for Azure AI Foundry, reusing *credential* if provided."""
    settings = get_settings()
    if credential is None:
        from azure.identity import DefaultAzureCredential
        credential = DefaultAzureCredential(exclude_environment_credential=True)
    return FoundryChatClient(
        project_endpoint=settings.azure_ai_project_endpoint,
        model=settings.azure_ai_model_deployment_name,
        credential=credential,
        function_invocation_configuration={"include_detailed_errors": True},
    )


def build_agent(
    client: FoundryChatClient,
    name: str,
    description: str,
    instructions: str,
    tools: list[Any],
    agent_dir: Path | None = None,
    middleware: list[Any] | None = None,
    context_providers: list[Any] | None = None,
) -> Any:
    """Create an agent using the provided client, instructions, tools, and optional middleware."""
    if context_providers is None:
        context_providers = [InMemoryHistoryProvider(load_messages=False)]

    if agent_dir is not None:
        skills_dir = agent_dir / "skills"
        if skills_dir.exists():
            discovered = [p.name for p in skills_dir.iterdir() if p.is_dir()]
            if discovered:
                logger.info(
                    "skills_discovered",
                    agent_name=name,
                    skill_count=len(discovered),
                    skill_names=discovered,
                )
                context_providers.append(
                    SkillsProvider(skill_paths=[skills_dir], require_script_approval=True)
                )
            else:
                logger.debug("skills_dir_empty", agent_name=name)
        else:
            logger.debug("skills_dir_missing", agent_name=name)

    return client.as_agent(
        name=name,
        description=description,
        instructions=instructions,
        tools=tools,
        middleware=middleware or [],
        context_providers=context_providers,
    )
