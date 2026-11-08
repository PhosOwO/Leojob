"""Application wiring for the first PydanticAI read-only query slice."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from jat.resume.llm import LlmConfig


def build_context_model(config: LlmConfig) -> Any:
    """Build the configured OpenAI-compatible model for no-tool context work."""
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider

    provider = OpenAICompatibleProvider(
        "job-application-model-service",
        base_url=config.base_url,
        api_key=config.api_key,
    )
    model = OpenAIChatModel(
        config.model,
        provider=provider,
        settings={"timeout": config.timeout_seconds},
    )
    return model


def build_query_agent(config: LlmConfig) -> Any:
    """Build the tool-capable job application agent on the configured model."""
    from jat.agent.pydantic_runtime import build_applications_agent

    return build_applications_agent(build_context_model(config))
