# Copyright (c) Microsoft. All rights reserved.

import operator
from copy import deepcopy
from functools import reduce
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from openai import AsyncStream
from openai.resources.chat.completions import AsyncCompletions as AsyncChatCompletions
from openai.types.chat import ChatCompletion, ChatCompletionChunk
from openai.types.chat.chat_completion import Choice
from openai.types.chat.chat_completion_chunk import Choice as ChunkChoice
from openai.types.chat.chat_completion_chunk import ChoiceDelta as ChunkChoiceDelta
from openai.types.chat.chat_completion_message import ChatCompletionMessage
from openai.types.completion_usage import CompletionUsage

from semantic_kernel.connectors.ai.function_choice_behavior import FunctionChoiceBehavior
from semantic_kernel.connectors.ai.open_ai.prompt_execution_settings.open_ai_prompt_execution_settings import (
    OpenAIChatPromptExecutionSettings,
)
from semantic_kernel.connectors.ai.open_ai.services.open_ai_chat_completion import OpenAIChatCompletion
from semantic_kernel.connectors.ai.prompt_execution_settings import PromptExecutionSettings
from semantic_kernel.contents import StreamingChatMessageContent
from semantic_kernel.contents.chat_history import ChatHistory
from semantic_kernel.contents.streaming_text_content import StreamingTextContent
from semantic_kernel.contents.text_content import TextContent
from semantic_kernel.exceptions.service_exceptions import (
    ServiceInvalidExecutionSettingsError,
    ServiceInvalidResponseError,
    ServiceResponseException,
)
from semantic_kernel.filters.filter_types import FilterTypes
from semantic_kernel.functions.kernel_arguments import KernelArguments
from semantic_kernel.functions.kernel_function_decorator import kernel_function
from semantic_kernel.kernel import Kernel


async def mock_async_process_chat_stream_response(arg1, response, tool_call_behavior, chat_history, kernel, arguments):
    mock_content = MagicMock(spec=StreamingChatMessageContent)
    yield [mock_content], None


@pytest.fixture
def mock_chat_completion_response() -> ChatCompletion:
    return ChatCompletion(
        id="test_id",
        choices=[
            Choice(index=0, message=ChatCompletionMessage(content="test", role="assistant"), finish_reason="stop")
        ],
        created=0,
        model="test",
        object="chat.completion",
    )


@pytest.fixture
def mock_streaming_chat_completion_response() -> AsyncStream[ChatCompletionChunk]:
    content = ChatCompletionChunk(
        id="test_id",
        choices=[ChunkChoice(index=0, delta=ChunkChoiceDelta(content="test", role="assistant"), finish_reason="stop")],
        created=0,
        model="test",
        object="chat.completion.chunk",
    )
    stream = MagicMock(spec=AsyncStream)
    stream.__aiter__.return_value = [content]
    return stream


# region Chat Message Content


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_cmc(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id")

    openai_chat_completion = OpenAIChatCompletion()
    await openai_chat_completion.get_chat_message_contents(
        chat_history=chat_history, settings=complete_prompt_execution_settings, kernel=kernel
    )
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=False,
        messages=openai_chat_completion._prepare_chat_history_for_request(chat_history),
    )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_cmc_singular(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id")

    openai_chat_completion = OpenAIChatCompletion()
    await openai_chat_completion.get_chat_message_content(
        chat_history=chat_history, settings=complete_prompt_execution_settings, kernel=kernel
    )
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=False,
        messages=openai_chat_completion._prepare_chat_history_for_request(chat_history),
    )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_cmc_singular_with_developer_instruction_propagates(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id")

    openai_chat_completion = OpenAIChatCompletion(instruction_role="developer")
    await openai_chat_completion.get_chat_message_content(
        chat_history=chat_history, settings=complete_prompt_execution_settings, kernel=kernel
    )
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=False,
        messages=openai_chat_completion._prepare_chat_history_for_request(chat_history),
    )
    assert openai_chat_completion.instruction_role == "developer"


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_cmc_prompt_execution_settings(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = PromptExecutionSettings(service_id="test_service_id")

    openai_chat_completion = OpenAIChatCompletion()
    await openai_chat_completion.get_chat_message_contents(
        chat_history=chat_history, settings=complete_prompt_execution_settings, kernel=kernel
    )
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=False,
        messages=openai_chat_completion._prepare_chat_history_for_request(chat_history),
    )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_cmc_function_call_behavior(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_chat_completion_response.choices = [
        Choice(
            index=0,
            message=ChatCompletionMessage(
                content=None,
                role="assistant",
                tool_calls=[
                    {
                        "id": "test id",
                        "function": {"name": "test-tool", "arguments": '{"key": "value"}'},
                        "type": "function",
                    }
                ],
            ),
            finish_reason="stop",
        )
    ]
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    orig_chat_history = deepcopy(chat_history)
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior=FunctionChoiceBehavior.Auto()
    )
    with patch(
        "semantic_kernel.kernel.Kernel.invoke_function_call",
        new_callable=AsyncMock,
    ) as mock_process_function_call:
        openai_chat_completion = OpenAIChatCompletion()
        await openai_chat_completion.get_chat_message_contents(
            chat_history=chat_history,
            settings=complete_prompt_execution_settings,
            kernel=kernel,
            arguments=KernelArguments(),
        )
        mock_create.assert_awaited_once_with(
            model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
            stream=False,
            messages=openai_chat_completion._prepare_chat_history_for_request(orig_chat_history),
        )
        mock_process_function_call.assert_awaited()


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_cmc_function_choice_behavior(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_chat_completion_response.choices = [
        Choice(
            index=0,
            message=ChatCompletionMessage(
                content=None,
                role="assistant",
                tool_calls=[
                    {
                        "id": "test id",
                        "function": {"name": "test-tool", "arguments": '{"key": "value"}'},
                        "type": "function",
                    }
                ],
            ),
            finish_reason="stop",
        )
    ]
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    orig_chat_history = deepcopy(chat_history)
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior=FunctionChoiceBehavior.Auto()
    )

    class MockPlugin:
        @kernel_function(name="test_tool")
        def test_tool(self, key: str):
            return "test"

    kernel.add_plugin(MockPlugin(), plugin_name="test_tool")

    with patch(
        "semantic_kernel.kernel.Kernel.invoke_function_call",
        new_callable=AsyncMock,
    ) as mock_process_function_call:
        openai_chat_completion = OpenAIChatCompletion()
        await openai_chat_completion.get_chat_message_contents(
            chat_history=chat_history,
            settings=complete_prompt_execution_settings,
            kernel=kernel,
            arguments=KernelArguments(),
        )
        mock_create.assert_awaited_once_with(
            model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
            stream=False,
            messages=openai_chat_completion._prepare_chat_history_for_request(orig_chat_history),
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "test_tool-test_tool",
                        "description": "",
                        "parameters": {
                            "type": "object",
                            "properties": {"key": {"type": "string"}},
                            "required": ["key"],
                        },
                    },
                }
            ],
            tool_choice="auto",
        )
        mock_process_function_call.assert_awaited()


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_cmc_fcb_parallel_func_calling_disabled(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_chat_completion_response.choices = [
        Choice(
            index=0,
            message=ChatCompletionMessage(
                content=None,
                role="assistant",
                tool_calls=[
                    {
                        "id": "test id",
                        "function": {"name": "test-tool", "arguments": '{"key": "value"}'},
                        "type": "function",
                    }
                ],
            ),
            finish_reason="stop",
        )
    ]
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    orig_chat_history = deepcopy(chat_history)
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id",
        function_choice_behavior=FunctionChoiceBehavior.Auto(),
        parallel_tool_calls=False,
    )

    class MockPlugin:
        @kernel_function(name="test_tool")
        def test_tool(self, key: str):
            return "test"

    kernel.add_plugin(MockPlugin(), plugin_name="test_tool")

    with patch(
        "semantic_kernel.kernel.Kernel.invoke_function_call",
        new_callable=AsyncMock,
    ) as mock_process_function_call:
        openai_chat_completion = OpenAIChatCompletion()
        await openai_chat_completion.get_chat_message_contents(
            chat_history=chat_history,
            settings=complete_prompt_execution_settings,
            kernel=kernel,
            arguments=KernelArguments(),
        )
        mock_create.assert_awaited_once_with(
            model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
            stream=False,
            messages=openai_chat_completion._prepare_chat_history_for_request(orig_chat_history),
            parallel_tool_calls=False,
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "test_tool-test_tool",
                        "description": "",
                        "parameters": {
                            "type": "object",
                            "properties": {"key": {"type": "string"}},
                            "required": ["key"],
                        },
                    },
                }
            ],
            tool_choice="auto",
        )
        mock_process_function_call.assert_awaited()


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_cmc_function_choice_behavior_missing_kwargs(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_chat_completion_response.choices = [
        Choice(
            index=0,
            message=ChatCompletionMessage(
                content=None,
                role="assistant",
                tool_calls=[
                    {
                        "id": "test id",
                        "function": {"name": "test-tool", "arguments": '{"key": "value"}'},
                        "type": "function",
                    }
                ],
            ),
            finish_reason="stop",
        )
    ]
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior=FunctionChoiceBehavior.Auto()
    )
    openai_chat_completion = OpenAIChatCompletion()
    with pytest.raises(ServiceInvalidExecutionSettingsError):
        await openai_chat_completion.get_chat_message_contents(
            chat_history=chat_history,
            settings=complete_prompt_execution_settings,
            arguments=KernelArguments(),
        )
    with pytest.raises(ServiceInvalidExecutionSettingsError):
        complete_prompt_execution_settings.number_of_responses = 2
        await openai_chat_completion.get_chat_message_contents(
            chat_history=chat_history,
            settings=complete_prompt_execution_settings,
            kernel=kernel,
            arguments=KernelArguments(),
        )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_cmc_no_fcc_in_response(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    orig_chat_history = deepcopy(chat_history)
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior="auto"
    )

    openai_chat_completion = OpenAIChatCompletion()
    await openai_chat_completion.get_chat_message_contents(
        chat_history=chat_history,
        settings=complete_prompt_execution_settings,
        kernel=kernel,
        arguments=KernelArguments(),
    )
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=False,
        messages=openai_chat_completion._prepare_chat_history_for_request(orig_chat_history),
    )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_cmc_structured_output_no_fcc(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id")

    # Define a mock response format
    class Test:
        name: str

    complete_prompt_execution_settings.response_format = Test

    openai_chat_completion = OpenAIChatCompletion()
    await openai_chat_completion.get_chat_message_contents(
        chat_history=chat_history, settings=complete_prompt_execution_settings, kernel=kernel
    )
    mock_create.assert_awaited_once()


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_cmc_run_out_of_auto_invoke_loop(
    mock_create: MagicMock,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    kernel.add_function("test", kernel_function(lambda key: "test", name="test"))
    mock_chat_completion_response.choices = [
        Choice(
            index=0,
            message=ChatCompletionMessage(
                content=None,
                role="assistant",
                tool_calls=[
                    {
                        "id": "test id",
                        "function": {"name": "test-test", "arguments": '{"key": "value"}'},
                        "type": "function",
                    }
                ],
            ),
            finish_reason="stop",
        )
    ]
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior="auto"
    )

    openai_chat_completion = OpenAIChatCompletion()
    await openai_chat_completion.get_chat_message_contents(
        chat_history=chat_history,
        settings=complete_prompt_execution_settings,
        kernel=kernel,
        arguments=KernelArguments(),
    )
    # call count is the default number of auto_invoke attempts, plus the final completion
    # when there has not been a answer.
    mock_create.call_count == 6


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_prompt_execution_settings(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_streaming_chat_completion_response: AsyncStream[ChatCompletionChunk],
    openai_unit_test_env,
):
    mock_create.return_value = mock_streaming_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = PromptExecutionSettings(service_id="test_service_id")

    openai_chat_completion = OpenAIChatCompletion()
    async for msg in openai_chat_completion.get_streaming_chat_message_contents(
        chat_history=chat_history, settings=complete_prompt_execution_settings, kernel=kernel
    ):
        assert isinstance(msg[0], StreamingChatMessageContent)
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=True,
        stream_options={"include_usage": True},
        messages=openai_chat_completion._prepare_chat_history_for_request(chat_history),
    )


@pytest.mark.parametrize(
    ("service_model_id", "settings_model_id"),
    [("a", "b"), ("service-model", "override-model")],
)
@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_chunks_use_effective_settings_model_id_when_settings_override(
    mock_create,
    service_model_id,
    settings_model_id,
    kernel: Kernel,
    chat_history: ChatHistory,
    openai_unit_test_env,
):
    content_chunk = ChatCompletionChunk(
        id="test_id",
        choices=[ChunkChoice(index=0, delta=ChunkChoiceDelta(content="test", role="assistant"), finish_reason="stop")],
        created=0,
        model=settings_model_id,
        object="chat.completion.chunk",
    )
    usage_chunk = ChatCompletionChunk(
        id="test_id",
        choices=[],
        created=0,
        model=settings_model_id,
        object="chat.completion.chunk",
        usage=CompletionUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
    )
    stream = MagicMock(spec=AsyncStream)
    stream.__aiter__.return_value = [content_chunk, usage_chunk]
    mock_create.return_value = stream
    chat_history.add_user_message("hello world")
    settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id", ai_model_id=settings_model_id)

    openai_chat_completion = OpenAIChatCompletion(ai_model_id=service_model_id)
    chunks = [
        msg[0]
        async for msg in openai_chat_completion.get_streaming_chat_message_contents(
            chat_history=chat_history, settings=settings, kernel=kernel
        )
    ]

    assert len(chunks) == 2
    assert all(chunk.ai_model_id == settings_model_id for chunk in chunks)
    assert reduce(operator.add, chunks).ai_model_id == settings_model_id


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock, side_effect=Exception)
async def test_cmc_general_exception(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id")

    openai_chat_completion = OpenAIChatCompletion()
    with pytest.raises(ServiceResponseException):
        await openai_chat_completion.get_chat_message_contents(
            chat_history=chat_history, settings=complete_prompt_execution_settings, kernel=kernel
        )


# region Streaming


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    openai_unit_test_env,
):
    content1 = ChatCompletionChunk(
        id="test_id",
        choices=[],
        created=0,
        model="test",
        object="chat.completion.chunk",
    )
    content2 = ChatCompletionChunk(
        id="test_id",
        choices=[ChunkChoice(index=0, delta=ChunkChoiceDelta(content="test", role="assistant"), finish_reason="stop")],
        created=0,
        model="test",
        object="chat.completion.chunk",
    )
    stream = MagicMock(spec=AsyncStream)
    stream.__aiter__.return_value = [content1, content2]
    mock_create.return_value = stream
    chat_history.add_user_message("hello world")
    orig_chat_history = deepcopy(chat_history)
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id")

    openai_chat_completion = OpenAIChatCompletion()
    async for msg in openai_chat_completion.get_streaming_chat_message_contents(
        chat_history=chat_history,
        settings=complete_prompt_execution_settings,
        kernel=kernel,
        arguments=KernelArguments(),
    ):
        assert isinstance(msg[0], StreamingChatMessageContent)
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=True,
        stream_options={"include_usage": True},
        messages=openai_chat_completion._prepare_chat_history_for_request(orig_chat_history),
    )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_singular(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    openai_unit_test_env,
):
    content1 = ChatCompletionChunk(
        id="test_id",
        choices=[],
        created=0,
        model="test",
        object="chat.completion.chunk",
    )
    content2 = ChatCompletionChunk(
        id="test_id",
        choices=[ChunkChoice(index=0, delta=ChunkChoiceDelta(content="test", role="assistant"), finish_reason="stop")],
        created=0,
        model="test",
        object="chat.completion.chunk",
    )
    stream = MagicMock(spec=AsyncStream)
    stream.__aiter__.return_value = [content1, content2]
    mock_create.return_value = stream
    chat_history.add_user_message("hello world")
    orig_chat_history = deepcopy(chat_history)
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id")

    openai_chat_completion = OpenAIChatCompletion()
    async for msg in openai_chat_completion.get_streaming_chat_message_content(
        chat_history=chat_history,
        settings=complete_prompt_execution_settings,
        kernel=kernel,
        arguments=KernelArguments(),
    ):
        assert isinstance(msg, StreamingChatMessageContent)
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=True,
        stream_options={"include_usage": True},
        messages=openai_chat_completion._prepare_chat_history_for_request(orig_chat_history),
    )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_structured_output_no_fcc(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    openai_unit_test_env,
):
    content1 = ChatCompletionChunk(
        id="test_id",
        choices=[],
        created=0,
        model="test",
        object="chat.completion.chunk",
    )
    content2 = ChatCompletionChunk(
        id="test_id",
        choices=[ChunkChoice(index=0, delta=ChunkChoiceDelta(content="test", role="assistant"), finish_reason="stop")],
        created=0,
        model="test",
        object="chat.completion.chunk",
    )
    stream = MagicMock(spec=AsyncStream)
    stream.__aiter__.return_value = [content1, content2]
    mock_create.return_value = stream
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id")

    # Define a mock response format
    class Test:
        name: str

    complete_prompt_execution_settings.response_format = Test
    openai_chat_completion = OpenAIChatCompletion()
    async for msg in openai_chat_completion.get_streaming_chat_message_content(
        chat_history=chat_history,
        settings=complete_prompt_execution_settings,
        kernel=kernel,
        arguments=KernelArguments(),
    ):
        assert isinstance(msg, StreamingChatMessageContent)
    mock_create.assert_awaited_once()


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_function_call_behavior(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_streaming_chat_completion_response,
    openai_unit_test_env,
):
    mock_create.return_value = mock_streaming_chat_completion_response
    chat_history.add_user_message("hello world")
    orig_chat_history = deepcopy(chat_history)
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior=FunctionChoiceBehavior.Auto()
    )
    with patch(
        "semantic_kernel.connectors.ai.open_ai.services.open_ai_chat_completion_base.OpenAIChatCompletionBase._process_function_call",
        new_callable=AsyncMock,
        return_value=None,
    ):
        openai_chat_completion = OpenAIChatCompletion()
        async for msg in openai_chat_completion.get_streaming_chat_message_contents(
            chat_history=chat_history,
            settings=complete_prompt_execution_settings,
            kernel=kernel,
            arguments=KernelArguments(),
        ):
            assert isinstance(msg[0], StreamingChatMessageContent)
        mock_create.assert_awaited_once_with(
            model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
            stream=True,
            stream_options={"include_usage": True},
            messages=openai_chat_completion._prepare_chat_history_for_request(orig_chat_history),
        )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_function_choice_behavior(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_streaming_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_streaming_chat_completion_response
    chat_history.add_user_message("hello world")
    orig_chat_history = deepcopy(chat_history)
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior=FunctionChoiceBehavior.Auto()
    )

    class MockPlugin:
        @kernel_function(name="test_tool")
        def test_tool(self, key: str):
            return "test"

    kernel.add_plugin(MockPlugin(), plugin_name="test_tool")

    with patch(
        "semantic_kernel.connectors.ai.open_ai.services.open_ai_chat_completion_base.OpenAIChatCompletionBase._process_function_call",
        new_callable=AsyncMock,
        return_value=None,
    ):
        openai_chat_completion = OpenAIChatCompletion()
        async for msg in openai_chat_completion.get_streaming_chat_message_contents(
            chat_history=chat_history,
            settings=complete_prompt_execution_settings,
            kernel=kernel,
            arguments=KernelArguments(),
        ):
            assert isinstance(msg[0], StreamingChatMessageContent)
        mock_create.assert_awaited_once_with(
            model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
            stream=True,
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "test_tool-test_tool",
                        "description": "",
                        "parameters": {
                            "type": "object",
                            "properties": {"key": {"type": "string"}},
                            "required": ["key"],
                        },
                    },
                }
            ],
            tool_choice="auto",
            stream_options={"include_usage": True},
            messages=openai_chat_completion._prepare_chat_history_for_request(orig_chat_history),
        )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_fcb_parallel_tool_call_disabled(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_streaming_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_streaming_chat_completion_response
    chat_history.add_user_message("hello world")
    orig_chat_history = deepcopy(chat_history)
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id",
        function_choice_behavior=FunctionChoiceBehavior.Auto(),
        parallel_tool_calls=False,
    )

    class MockPlugin:
        @kernel_function(name="test_tool")
        def test_tool(self, key: str):
            return "test"

    kernel.add_plugin(MockPlugin(), plugin_name="test_tool")

    with patch(
        "semantic_kernel.connectors.ai.open_ai.services.open_ai_chat_completion_base.OpenAIChatCompletionBase._process_function_call",
        new_callable=AsyncMock,
        return_value=None,
    ):
        openai_chat_completion = OpenAIChatCompletion()
        async for msg in openai_chat_completion.get_streaming_chat_message_contents(
            chat_history=chat_history,
            settings=complete_prompt_execution_settings,
            kernel=kernel,
            arguments=KernelArguments(),
        ):
            assert isinstance(msg[0], StreamingChatMessageContent)
        mock_create.assert_awaited_once_with(
            model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
            stream=True,
            parallel_tool_calls=False,
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "test_tool-test_tool",
                        "description": "",
                        "parameters": {
                            "type": "object",
                            "properties": {"key": {"type": "string"}},
                            "required": ["key"],
                        },
                    },
                }
            ],
            tool_choice="auto",
            stream_options={"include_usage": True},
            messages=openai_chat_completion._prepare_chat_history_for_request(orig_chat_history),
        )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_function_choice_behavior_missing_kwargs(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_streaming_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_streaming_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior=FunctionChoiceBehavior.Auto()
    )
    openai_chat_completion = OpenAIChatCompletion()
    with pytest.raises(ServiceInvalidExecutionSettingsError):
        [
            msg
            async for msg in openai_chat_completion.get_streaming_chat_message_contents(
                chat_history=chat_history,
                settings=complete_prompt_execution_settings,
                arguments=KernelArguments(),
            )
        ]
    with pytest.raises(ServiceInvalidExecutionSettingsError):
        complete_prompt_execution_settings.number_of_responses = 2
        [
            msg
            async for msg in openai_chat_completion.get_streaming_chat_message_contents(
                chat_history=chat_history,
                settings=complete_prompt_execution_settings,
                kernel=kernel,
                arguments=KernelArguments(),
            )
        ]


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_no_fcc_in_response(
    mock_create,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_streaming_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_streaming_chat_completion_response
    chat_history.add_user_message("hello world")
    orig_chat_history = deepcopy(chat_history)
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior="auto"
    )

    openai_chat_completion = OpenAIChatCompletion()
    [
        msg
        async for msg in openai_chat_completion.get_streaming_chat_message_contents(
            chat_history=chat_history,
            settings=complete_prompt_execution_settings,
            kernel=kernel,
            arguments=KernelArguments(),
        )
    ]
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=True,
        stream_options={"include_usage": True},
        messages=openai_chat_completion._prepare_chat_history_for_request(orig_chat_history),
    )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_run_out_of_auto_invoke_loop(
    mock_create: MagicMock,
    kernel: Kernel,
    chat_history: ChatHistory,
    openai_unit_test_env,
):
    kernel.add_function("test", kernel_function(lambda key: "test", name="test"))
    content = ChatCompletionChunk(
        id="test_id",
        choices=[
            ChunkChoice(
                index=0,
                finish_reason="tool_calls",
                delta=ChunkChoiceDelta(
                    role="assistant",
                    tool_calls=[
                        {
                            "index": 0,
                            "id": "test id",
                            "function": {"name": "test-test", "arguments": '{"key": "value"}'},
                            "type": "function",
                        }
                    ],
                ),
            )
        ],
        created=0,
        model="test",
        object="chat.completion.chunk",
    )
    stream = MagicMock(spec=AsyncStream)
    stream.__aiter__.return_value = [content]
    mock_create.return_value = stream
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior="auto"
    )

    openai_chat_completion = OpenAIChatCompletion()
    [
        msg
        async for msg in openai_chat_completion.get_streaming_chat_message_contents(
            chat_history=chat_history,
            settings=complete_prompt_execution_settings,
            kernel=kernel,
            arguments=KernelArguments(),
        )
    ]
    # call count is the default number of auto_invoke attempts, plus the final completion
    # when there has not been a answer.
    assert mock_create.call_count == 6
    # the final completion is requested without tools
    assert "tools" not in mock_create.call_args.kwargs


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_required_function_choice_streams_final_answer(
    mock_create: MagicMock,
    kernel: Kernel,
    chat_history: ChatHistory,
    openai_unit_test_env,
):
    kernel.add_function("test", kernel_function(lambda key: "test", name="test"))
    tool_call_chunk = ChatCompletionChunk(
        id="test_id",
        choices=[
            ChunkChoice(
                index=0,
                finish_reason="tool_calls",
                delta=ChunkChoiceDelta(
                    role="assistant",
                    tool_calls=[
                        {
                            "index": 0,
                            "id": "test id",
                            "function": {"name": "test-test", "arguments": '{"key": "value"}'},
                            "type": "function",
                        }
                    ],
                ),
            )
        ],
        created=0,
        model="test",
        object="chat.completion.chunk",
    )
    answer_chunk = ChatCompletionChunk(
        id="test_id",
        choices=[
            ChunkChoice(index=0, delta=ChunkChoiceDelta(content="answer", role="assistant"), finish_reason="stop")
        ],
        created=0,
        model="test",
        object="chat.completion.chunk",
    )
    tool_call_stream = MagicMock(spec=AsyncStream)
    tool_call_stream.__aiter__.return_value = [tool_call_chunk]
    answer_stream = MagicMock(spec=AsyncStream)
    answer_stream.__aiter__.return_value = [answer_chunk]
    mock_create.side_effect = [tool_call_stream, answer_stream]
    chat_history.add_user_message("hello world")
    settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior=FunctionChoiceBehavior.Required()
    )

    openai_chat_completion = OpenAIChatCompletion()
    text = "".join([
        str(msg[0])
        async for msg in openai_chat_completion.get_streaming_chat_message_contents(
            chat_history=chat_history,
            settings=settings,
            kernel=kernel,
            arguments=KernelArguments(),
        )
        if msg[0].role == "assistant"
    ])

    # Required() allows one auto invoke attempt, after which the answer must still be streamed.
    assert mock_create.call_count == 2
    assert "tools" not in mock_create.call_args.kwargs
    assert text == "answer"


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_no_stream(
    mock_create, kernel: Kernel, chat_history: ChatHistory, openai_unit_test_env, mock_chat_completion_response
):
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id")

    openai_chat_completion = OpenAIChatCompletion()
    with pytest.raises(ServiceInvalidResponseError):
        [
            msg
            async for msg in openai_chat_completion.get_streaming_chat_message_contents(
                chat_history=chat_history,
                settings=complete_prompt_execution_settings,
                kernel=kernel,
                arguments=KernelArguments(),
            )
        ]


# region TextContent


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_tc(
    mock_create,
    chat_history: ChatHistory,
    mock_chat_completion_response: ChatCompletion,
    openai_unit_test_env,
):
    mock_create.return_value = mock_chat_completion_response
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id")

    openai_chat_completion = OpenAIChatCompletion()
    tc = await openai_chat_completion.get_text_contents(prompt="test", settings=complete_prompt_execution_settings)
    assert isinstance(tc[0], TextContent)
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=False,
        messages=[{"role": "user", "content": "test"}],
    )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_stc(
    mock_create,
    mock_streaming_chat_completion_response,
    openai_unit_test_env,
):
    mock_create.return_value = mock_streaming_chat_completion_response
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(service_id="test_service_id")
    openai_chat_completion = OpenAIChatCompletion()
    async for msg in openai_chat_completion.get_streaming_text_contents(
        prompt="test",
        settings=complete_prompt_execution_settings,
    ):
        assert isinstance(msg[0], StreamingTextContent)
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=True,
        messages=[{"role": "user", "content": "test"}],
    )


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_stc_with_msgs(
    mock_create,
    mock_streaming_chat_completion_response,
    openai_unit_test_env,
):
    mock_create.return_value = mock_streaming_chat_completion_response
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", messages=[{"role": "system", "content": "system prompt"}]
    )
    openai_chat_completion = OpenAIChatCompletion()
    async for msg in openai_chat_completion.get_streaming_text_contents(
        prompt="test",
        settings=complete_prompt_execution_settings,
    ):
        assert isinstance(msg[0], StreamingTextContent)
    mock_create.assert_awaited_once_with(
        model=openai_unit_test_env["OPENAI_CHAT_MODEL_ID"],
        stream=True,
        messages=[{"role": "system", "content": "system prompt"}, {"role": "user", "content": "test"}],
    )


# region Autoinvoke


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_terminate_through_filter(
    mock_create: MagicMock,
    kernel: Kernel,
    chat_history: ChatHistory,
    openai_unit_test_env,
):
    kernel.add_function("test", kernel_function(lambda key: "test", name="test"))

    @kernel.filter(FilterTypes.AUTO_FUNCTION_INVOCATION)
    async def auto_invoke_terminate(context, next):
        await next(context)
        context.terminate = True

    content = ChatCompletionChunk(
        id="test_id",
        choices=[
            ChunkChoice(
                index=0,
                finish_reason="tool_calls",
                delta=ChunkChoiceDelta(
                    role="assistant",
                    tool_calls=[
                        {
                            "index": 0,
                            "id": "test id",
                            "function": {"name": "test-test", "arguments": '{"key": "value"}'},
                            "type": "function",
                        }
                    ],
                ),
            )
        ],
        created=0,
        model="test",
        object="chat.completion.chunk",
    )
    stream = MagicMock(spec=AsyncStream)
    stream.__aiter__.return_value = [content]
    mock_create.return_value = stream
    chat_history.add_user_message("hello world")
    complete_prompt_execution_settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", function_choice_behavior="auto"
    )

    openai_chat_completion = OpenAIChatCompletion()
    [
        msg
        async for msg in openai_chat_completion.get_streaming_chat_message_contents(
            chat_history=chat_history,
            settings=complete_prompt_execution_settings,
            kernel=kernel,
            arguments=KernelArguments(),
        )
    ]
    # call count should be 1 here because we terminate
    mock_create.call_count == 1


@patch.object(AsyncChatCompletions, "create", new_callable=AsyncMock)
async def test_scmc_every_choice_and_usage_chunk_use_settings_model_id(
    mock_create,
    chat_history: ChatHistory,
    openai_unit_test_env,
):
    content_chunk = ChatCompletionChunk(
        id="test_id",
        choices=[
            ChunkChoice(index=i, delta=ChunkChoiceDelta(content="test", role="assistant"), finish_reason="stop")
            for i in range(2)
        ],
        created=0,
        model="override-model",
        object="chat.completion.chunk",
    )
    usage_chunk = ChatCompletionChunk(
        id="test_id",
        choices=[],
        created=0,
        model="override-model",
        object="chat.completion.chunk",
        usage=CompletionUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
    )
    stream = MagicMock(spec=AsyncStream)
    stream.__aiter__.return_value = [content_chunk, usage_chunk]
    mock_create.return_value = stream
    chat_history.add_user_message("hello world")
    settings = OpenAIChatPromptExecutionSettings(
        service_id="test_service_id", ai_model_id="override-model", number_of_responses=2
    )

    openai_chat_completion = OpenAIChatCompletion(ai_model_id="service-model")
    batches = [
        batch
        async for batch in openai_chat_completion._inner_get_streaming_chat_message_contents(chat_history, settings)
    ]

    assert [len(batch) for batch in batches] == [2, 2]
    assert all(content.ai_model_id == "override-model" for batch in batches for content in batch)


def test_reasoning_content_preserved_with_tool_calls(openai_unit_test_env):
    """Regression test for #14970: reasoning_content on tool-call responses is preserved in ChatHistory requests."""
    from openai.types.chat.chat_completion_message_tool_call import ChatCompletionMessageToolCall, Function
    from semantic_kernel.contents.chat_message_content import ChatMessageContent
    from semantic_kernel.contents.reasoning_content import ReasoningContent

    message = ChatCompletionMessage(
        role="assistant",
        content=None,
        tool_calls=[
            ChatCompletionMessageToolCall(
                id="call_1",
                type="function",
                function=Function(name="get_weather", arguments='{"city":"Paris"}'),
            )
        ],
        reasoning_content="Need to check the weather in Paris.",
    )
    response = ChatCompletion(
        id="resp_1",
        choices=[Choice(index=0, message=message, finish_reason="tool_calls")],
        created=0,
        model="deepseek-reasoner",
        object="chat.completion",
    )

    service = OpenAIChatCompletion()
    chat_msg = service._create_chat_message_content(response, response.choices[0], {})

    assert chat_msg.content == ""
    assert any(isinstance(item, ReasoningContent) and item.text == "Need to check the weather in Paris." for item in chat_msg.items)

    history = ChatHistory()
    history.add_user_message("Weather in Paris?")
    history.add_message(chat_msg)

    prepared = service._prepare_chat_history_for_request(history)
    assistant_payload = prepared[1]
    assert assistant_payload["role"] == "assistant"
    assert assistant_payload["reasoning_content"] == "Need to check the weather in Paris."
    assert len(assistant_payload["tool_calls"]) == 1


def test_reasoning_content_preserved_on_direct_answer(openai_unit_test_env):
    """Regression test for #14970: reasoning_content on direct text responses is replayed without breaking content."""
    from semantic_kernel.contents.chat_message_content import ChatMessageContent
    from semantic_kernel.contents.reasoning_content import ReasoningContent

    message = ChatCompletionMessage(
        role="assistant",
        content="42",
        reasoning_content="Computing the answer.",
    )
    response = ChatCompletion(
        id="resp_2",
        choices=[Choice(index=0, message=message, finish_reason="stop")],
        created=0,
        model="deepseek-reasoner",
        object="chat.completion",
    )

    service = OpenAIChatCompletion()
    chat_msg = service._create_chat_message_content(response, response.choices[0], {})

    assert chat_msg.content == "42"
    assert any(isinstance(item, ReasoningContent) and item.text == "Computing the answer." for item in chat_msg.items)

    history = ChatHistory()
    history.add_user_message("What is the answer?")
    history.add_message(chat_msg)

    prepared = service._prepare_chat_history_for_request(history)
    assert prepared[1] == {
        "role": "assistant",
        "content": "42",
        "reasoning_content": "Computing the answer.",
    }


def test_streaming_reasoning_content_preserved(openai_unit_test_env):
    """Regression test for #14970: streaming delta.reasoning_content is captured and replayed."""
    from semantic_kernel.contents.streaming_reasoning_content import StreamingReasoningContent

    service = OpenAIChatCompletion()
    chunk1 = ChatCompletionChunk(
        id="c1",
        choices=[ChunkChoice(index=0, delta=ChunkChoiceDelta(role="assistant", reasoning_content="Step 1. "), finish_reason=None)],
        created=0,
        model="deepseek-reasoner",
        object="chat.completion.chunk",
    )
    chunk2 = ChatCompletionChunk(
        id="c2",
        choices=[ChunkChoice(index=0, delta=ChunkChoiceDelta(reasoning_content="Step 2.", content="Done."), finish_reason="stop")],
        created=0,
        model="deepseek-reasoner",
        object="chat.completion.chunk",
    )

    s1 = service._create_streaming_chat_message_content(chunk1, chunk1.choices[0], {}, 0)
    s2 = service._create_streaming_chat_message_content(chunk2, chunk2.choices[0], {}, 0)
    combined = s1 + s2

    assert combined.content == "Done."
    assert any(isinstance(item, StreamingReasoningContent) and item.text == "Step 1. Step 2." for item in combined.items)

    history = ChatHistory()
    history.add_message(combined)
    prepared = service._prepare_chat_history_for_request(history)
    assert prepared[0] == {
        "role": "assistant",
        "content": "Done.",
        "reasoning_content": "Step 1. Step 2.",
    }


def test_reasoning_content_empty_string_and_none_text_preserved(openai_unit_test_env):
    """Regression test for #14970: empty reasoning_content='' and ReasoningContent(text=None) are handled safely."""
    from semantic_kernel.contents.chat_message_content import ChatMessageContent
    from semantic_kernel.contents.reasoning_content import ReasoningContent

    message = ChatCompletionMessage(role="assistant", content="ok", reasoning_content="")
    response = ChatCompletion(
        id="resp_empty",
        choices=[Choice(index=0, message=message, finish_reason="stop")],
        created=0,
        model="deepseek-reasoner",
        object="chat.completion",
    )

    service = OpenAIChatCompletion()
    chat_msg = service._create_chat_message_content(response, response.choices[0], {})
    assert any(isinstance(item, ReasoningContent) and item.text == "" for item in chat_msg.items)

    history = ChatHistory()
    history.add_message(chat_msg)
    history.add_message(
        ChatMessageContent(
            role="assistant",
            items=[ReasoningContent(text=None), TextContent(text="next")],
        )
    )

    prepared = service._prepare_chat_history_for_request(history)
    assert prepared[0] == {"role": "assistant", "content": "ok", "reasoning_content": ""}
    assert prepared[1] == {"role": "assistant", "content": "next", "reasoning_content": ""}
