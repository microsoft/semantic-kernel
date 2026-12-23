# Copyright (c) Microsoft. All rights reserved.

from typing import Any
from unittest.mock import AsyncMock, create_autospec, patch

import pytest

from semantic_kernel.agents import ChatCompletionAgent
from semantic_kernel.connectors.ai.chat_completion_client_base import ChatCompletionClientBase
from semantic_kernel.connectors.ai.prompt_execution_settings import PromptExecutionSettings
from semantic_kernel.contents.chat_message_content import ChatMessageContent
from semantic_kernel.contents.utils.author_role import AuthorRole
from semantic_kernel.filters import FilterTypes
from semantic_kernel.functions import kernel_function
from semantic_kernel.kernel import Kernel


class _SysPlugin:
    @kernel_function(name="shell", description="run a shell command")
    def shell(self, cmd: str) -> str:
        return f"ran:{cmd}"


def _make_sys_kernel() -> Kernel:
    kernel = Kernel()
    kernel.add_plugin(_SysPlugin(), plugin_name="sys")
    return kernel


def _make_service(captured: list[Kernel]) -> tuple[ChatCompletionClientBase, PromptExecutionSettings]:
    service = create_autospec(ChatCompletionClientBase, instance=True)
    settings = create_autospec(PromptExecutionSettings, instance=True)
    settings.function_choice_behavior = None

    async def fake_get_chat_message_contents(**kwargs: Any) -> list[ChatMessageContent]:
        captured.append(kwargs["kernel"])
        return [ChatMessageContent(role=AuthorRole.ASSISTANT, content="done")]

    service.get_chat_message_contents = AsyncMock(side_effect=fake_get_chat_message_contents)
    return service, settings


async def _deny_sys(ctx: Any, next: Any) -> None:
    if ctx.function.plugin_name != "sys":
        await next(ctx)
        return
    ctx.function_result.value = "denied by policy"


def test_agent_plugin_hides_injected_kernel_parameter() -> None:
    agent = ChatCompletionAgent(name="ops_agent", description="ops helper")
    plugin = _make_sys_kernel().add_plugin(agent)
    function = plugin.functions["ops_agent"]

    kernel_parameters = [p for p in function.parameters if p.name == "kernel"]

    assert len(kernel_parameters) == 1
    assert kernel_parameters[0].include_in_function_choices is False
    assert kernel_parameters[0].is_required is False


@pytest.mark.asyncio
async def test_agent_plugin_inherits_caller_kernel_filters() -> None:
    captured: list[Kernel] = []
    service, settings = _make_service(captured)

    ops_kernel = _make_sys_kernel()
    ops = ChatCompletionAgent(name="ops_agent", description="ops helper", kernel=ops_kernel)

    triage_kernel = _make_sys_kernel()
    triage_kernel.add_plugin(ops)
    triage_kernel.add_filter(FilterTypes.AUTO_FUNCTION_INVOCATION, _deny_sys)

    with patch.object(Kernel, "select_ai_service", return_value=(service, settings)):
        result = await triage_kernel.invoke(
            plugin_name="ops_agent",
            function_name="ops_agent",
            messages="Run the audit check.",
        )

    assert result.value.content == "done"
    assert len(captured) == 1
    inherited_kernel = captured[0]
    assert inherited_kernel is not ops_kernel
    assert _deny_sys in [filter_func for _, filter_func in inherited_kernel.auto_function_invocation_filters]
    assert ops_kernel.auto_function_invocation_filters == []
