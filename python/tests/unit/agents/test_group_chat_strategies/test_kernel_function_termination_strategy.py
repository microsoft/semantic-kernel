# Copyright (c) Microsoft. All rights reserved.

from unittest.mock import AsyncMock, MagicMock

import pytest

from semantic_kernel.agents.strategies import KernelFunctionTerminationStrategy
from semantic_kernel.connectors.ai.prompt_execution_settings import PromptExecutionSettings
from semantic_kernel.contents.chat_message_content import ChatMessageContent
from semantic_kernel.functions.kernel_arguments import KernelArguments
from semantic_kernel.functions.kernel_function import KernelFunction
from semantic_kernel.kernel import Kernel
from tests.unit.agents.test_agent import MockAgent


async def test_should_agent_terminate_with_result_true():
    agent = MockAgent(id="test-agent-id")
    history = [MagicMock(spec=ChatMessageContent)]

    mock_function = AsyncMock(spec=KernelFunction)
    mock_function.invoke.return_value = MagicMock(value=True)
    mock_kernel = MagicMock(spec=Kernel)

    strategy = KernelFunctionTerminationStrategy(
        agents=[agent], function=mock_function, kernel=mock_kernel, result_parser=lambda result: result.value
    )

    result = await strategy.should_agent_terminate(agent, history)

    assert result is True
    mock_function.invoke.assert_awaited_once()


async def test_should_agent_terminate_with_result_false():
    agent = MockAgent(id="test-agent-id")
    history = [MagicMock(spec=ChatMessageContent)]

    mock_function = AsyncMock(spec=KernelFunction)
    mock_function.invoke.return_value = MagicMock(value=False)
    mock_kernel = MagicMock(spec=Kernel)

    strategy = KernelFunctionTerminationStrategy(
        agents=[agent], function=mock_function, kernel=mock_kernel, result_parser=lambda result: result.value
    )

    result = await strategy.should_agent_terminate(agent, history)

    assert result is False
    mock_function.invoke.assert_awaited_once()


async def test_should_agent_terminate_with_none_result():
    agent = MockAgent(id="test-agent-id")
    history = [MagicMock(spec=ChatMessageContent)]

    mock_function = AsyncMock(spec=KernelFunction)
    mock_function.invoke.return_value = None
    mock_kernel = MagicMock(spec=Kernel)

    strategy = KernelFunctionTerminationStrategy(
        agents=[agent],
        function=mock_function,
        kernel=mock_kernel,
        result_parser=lambda result: result.value if result else False,
    )

    result = await strategy.should_agent_terminate(agent, history)

    assert result is False
    mock_function.invoke.assert_awaited_once()


@pytest.mark.parametrize("use_settings_key", [False, True], ids=["constructor", "settings-key"])
async def test_should_agent_terminate_custom_arguments(use_settings_key):
    agent = MockAgent(id="test-agent-id")
    history = [MagicMock(spec=ChatMessageContent)]

    mock_function = AsyncMock(spec=KernelFunction)
    mock_function.invoke.return_value = MagicMock(value=True)
    mock_kernel = MagicMock(spec=Kernel)

    settings = PromptExecutionSettings(service_id="routing")
    constructor_settings = PromptExecutionSettings(service_id="fallback") if use_settings_key else settings
    custom_args = KernelArguments(settings=constructor_settings, routing="template value")
    if use_settings_key:
        custom_args["settings"] = {"routing": settings}

    strategy = KernelFunctionTerminationStrategy(
        agents=[agent],
        function=mock_function,
        kernel=mock_kernel,
        arguments=custom_args,
        result_parser=lambda result: result.value,
    )

    result = await strategy.should_agent_terminate(agent, history)

    assert result is True
    invoked_args = mock_function.invoke.await_args.kwargs["arguments"]
    assert invoked_args.execution_settings == {"routing": settings}
    assert invoked_args["routing"] == "template value"
    assert "settings" not in invoked_args


async def test_should_agent_terminate_result_parser_awaitable():
    agent = MockAgent(id="test-agent-id")
    history = [MagicMock(spec=ChatMessageContent)]

    mock_function = AsyncMock(spec=KernelFunction)
    mock_function.invoke.return_value = MagicMock(value=True)
    mock_kernel = MagicMock(spec=Kernel)

    async def mock_result_parser(result):
        return result.value

    strategy = KernelFunctionTerminationStrategy(
        agents=[agent], function=mock_function, kernel=mock_kernel, result_parser=mock_result_parser
    )

    result = await strategy.should_agent_terminate(agent, history)

    assert result is True
    mock_function.invoke.assert_awaited_once()


async def test_should_agent_terminate_default_result_parser_true():
    """Default result_parser must accept the function result (regression for #14589)."""
    agent = MockAgent(id="test-agent-id")
    history = [MagicMock(spec=ChatMessageContent)]

    mock_function = AsyncMock(spec=KernelFunction)
    mock_result = MagicMock()
    mock_result.__str__.return_value = "true"
    mock_function.invoke.return_value = mock_result
    mock_kernel = MagicMock(spec=Kernel)

    strategy = KernelFunctionTerminationStrategy(agents=[agent], function=mock_function, kernel=mock_kernel)

    result = await strategy.should_agent_terminate(agent, history)

    assert result is True
    mock_function.invoke.assert_awaited_once()


async def test_should_agent_terminate_default_result_parser_false():
    """Default result_parser treats non-true strings as continue."""
    agent = MockAgent(id="test-agent-id")
    history = [MagicMock(spec=ChatMessageContent)]

    mock_function = AsyncMock(spec=KernelFunction)
    mock_result = MagicMock()
    mock_result.__str__.return_value = "no"
    mock_function.invoke.return_value = mock_result
    mock_kernel = MagicMock(spec=Kernel)

    strategy = KernelFunctionTerminationStrategy(agents=[agent], function=mock_function, kernel=mock_kernel)

    result = await strategy.should_agent_terminate(agent, history)

    assert result is False
    mock_function.invoke.assert_awaited_once()
