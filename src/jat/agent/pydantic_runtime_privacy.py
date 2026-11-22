"""Internal pydantic runtime privacy module."""

from __future__ import annotations

import json

from contextlib import asynccontextmanager

from typing import Any, AsyncGenerator, Literal

from pydantic_ai import (
    Agent,
    AgentRunResultEvent,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    RunContext,
)

from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter, ModelResponse

from pydantic_ai.models import ModelRequestParameters

from pydantic_ai.models.wrapper import WrapperModel

from pydantic_ai.settings import ModelSettings

from jat.agent.pydantic_runtime_models import PrivacyChecker

class PrivacyCheckedModel(WrapperModel):
    """Check serialized messages on every actual request before they reach a provider."""

    def __init__(self, wrapped: Any, privacy_checker: PrivacyChecker) -> None:
        super().__init__(wrapped)
        self.privacy_checker = privacy_checker

    def _check_request(
        self,
        messages: list[ModelMessage],
        parameters: ModelRequestParameters,
    ) -> None:
        tool_definitions = [*parameters.function_tools, *parameters.output_tools]
        payload = json.dumps(
            {
                "messages": json.loads(ModelMessagesTypeAdapter.dump_json(messages)),
                "instructions": [part.content for part in (parameters.instruction_parts or [])],
                "tools": [
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters_json_schema,
                    }
                    for tool in tool_definitions
                ],
                "output_template": parameters.prompted_output_template,
            },
            ensure_ascii=False,
        )
        self.privacy_checker(payload)

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        self._check_request(messages, model_request_parameters)
        return await super().request(messages, model_settings, model_request_parameters)

    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncGenerator[Any]:
        self._check_request(messages, model_request_parameters)
        async with super().request_stream(
            messages, model_settings, model_request_parameters, run_context
        ) as response_stream:
            yield response_stream
