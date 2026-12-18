# Copyright (c) Microsoft. All rights reserved.

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from azure.ai.inference.aio import ChatCompletionsClient
from azure.ai.inference.models import JsonSchemaFormat, StreamingChatCompletionsUpdate, UserMessage
from azure.core.credentials import AzureKeyCredential
from pydantic import BaseModel, Field

from semantic_kernel.connectors.ai.azure_ai_inference import (
    AzureAIInferenceChatCompletion,
    AzureAIInferenceChatPromptExecutionSettings,
)
from semantic_kernel.connectors.ai.azure_ai_inference.azure_ai_inference_settings import AzureAIInferenceSettings
from semantic_kernel.connectors.ai.function_choice_behavior import FunctionChoiceBehavior
from semantic_kernel.contents.chat_history import ChatHistory
from semantic_kernel.contents.function_call_content import FunctionCallContent
from semantic_kernel.contents.utils.finish_reason import FinishReason
from semantic_kernel.exceptions.service_exceptions import (
    ServiceInitializationError,
    ServiceInvalidExecutionSettingsError,
)
from semantic_kernel.functions.kernel_arguments import KernelArguments
from semantic_kernel.kernel import Kernel
from semantic_kernel.utils.telemetry.user_agent import SEMANTIC_KERNEL_USER_AGENT


# region init
def test_azure_ai_inference_chat_completion_init(azure_ai_inference_unit_test_env, model_id) -> None:
    """Test initialization of AzureAIInferenceChatCompletion"""
    azure_ai_inference = AzureAIInferenceChatCompletion(model_id, instruction_role="developer")

    assert azure_ai_inference.ai_model_id == model_id
    assert azure_ai_inference.service_id == model_id
    assert isinstance(azure_ai_inference.client, ChatCompletionsClient)
    assert azure_ai_inference.instruction_role == "developer"


@patch("azure.ai.inference.aio.ChatCompletionsClient.__init__", return_value=None)
def test_azure_ai_inference_chat_completion_client_init(
    mock_client, azure_ai_inference_unit_test_env, model_id
) -> None:
    """Test initialization of the Azure AI Inference client"""
    endpoint = azure_ai_inference_unit_test_env["AZURE_AI_INFERENCE_ENDPOINT"]
    api_key = azure_ai_inference_unit_test_env["AZURE_AI_INFERENCE_API_KEY"]
    settings = AzureAIInferenceSettings(endpoint=endpoint, api_key=api_key)

    _ = AzureAIInferenceChatCompletion(model_id)

    assert mock_client.call_count == 1
    assert isinstance(mock_client.call_args.kwargs["endpoint"], str)
    assert mock_client.call_args.kwargs["endpoint"] == str(settings.endpoint)
    assert isinstance(mock_client.call_args.kwargs["credential"], AzureKeyCredential)
    assert mock_client.call_args.kwargs["credential"].key == settings.api_key.get_secret_value()
    assert mock_client.call_args.kwargs["user_agent"] == SEMANTIC_KERNEL_USER_AGENT


def test_azure_ai_inference_chat_completion_init_with_service_id(
    azure_ai_inference_unit_test_env, model_id, service_id
) -> None:
    """Test initialization of AzureAIInferenceChatCompletion with service_id"""
    azure_ai_inference = AzureAIInferenceChatCompletion(model_id, service_id=service_id)

    assert azure_ai_inference.ai_model_id == model_id
    assert azure_ai_inference.service_id == service_id
    assert isinstance(azure_ai_inference.client, ChatCompletionsClient)


def test_azure_ai_inference_chat_completion_init_with_api_version(azure_ai_inference_unit_test_env, model_id) -> None:
    """Test initialization of AzureAIInferenceChatCompletion with api_version"""
    azure_ai_inference = AzureAIInferenceChatCompletion(model_id, api_version="2024-02-15-test")

    assert azure_ai_inference.ai_model_id == model_id
    assert isinstance(azure_ai_inference.client, ChatCompletionsClient)
    assert azure_ai_inference.client._config.api_version == "2024-02-15-test"


@pytest.mark.parametrize(
    "azure_ai_inference_client",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
def test_azure_ai_inference_chat_completion_init_with_custom_client(azure_ai_inference_client, model_id) -> None:
    """Test initialization of AzureAIInferenceChatCompletion with custom client"""
    client = azure_ai_inference_client
    azure_ai_inference = AzureAIInferenceChatCompletion(model_id, client=client)

    assert azure_ai_inference.ai_model_id == model_id
    assert azure_ai_inference.service_id == model_id
    assert azure_ai_inference.client == client


@pytest.mark.parametrize("exclude_list", [["AZURE_AI_INFERENCE_ENDPOINT"]], indirect=True)
def test_azure_ai_inference_chat_completion_init_with_empty_endpoint(
    azure_ai_inference_unit_test_env, model_id
) -> None:
    """Test initialization of AzureAIInferenceChatCompletion with empty endpoint"""
    with pytest.raises(ServiceInitializationError):
        AzureAIInferenceChatCompletion(model_id, env_file_path="fake_path")


def test_prompt_execution_settings_class(azure_ai_inference_unit_test_env, model_id) -> None:
    azure_ai_inference = AzureAIInferenceChatCompletion(model_id)
    assert azure_ai_inference.get_prompt_execution_settings_class() == AzureAIInferenceChatPromptExecutionSettings


# endregion init


# region chat completion


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_chat_completion(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
    mock_azure_ai_inference_chat_completion_response,
) -> None:
    """Test completion of AzureAIInferenceChatCompletion"""
    user_message_content: str = "Hello"
    chat_history.add_user_message(user_message_content)
    settings = AzureAIInferenceChatPromptExecutionSettings()

    mock_complete.return_value = mock_azure_ai_inference_chat_completion_response

    responses = await azure_ai_inference_service.get_chat_message_contents(chat_history=chat_history, settings=settings)

    mock_complete.assert_awaited_once_with(
        messages=[UserMessage(content=user_message_content)],
        model=model_id,
        model_extras=None,
        **settings.prepare_settings_dict(),
    )
    assert len(responses) == 1
    assert responses[0].role == "assistant"
    assert responses[0].content == "Hello"


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_chat_completion_with_standard_parameters(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
    mock_azure_ai_inference_chat_completion_response,
) -> None:
    """Test completion of AzureAIInferenceChatCompletion with standard OpenAI parameters"""
    user_message_content: str = "Hello"
    chat_history.add_user_message(user_message_content)

    settings = AzureAIInferenceChatPromptExecutionSettings(
        frequency_penalty=0.5,
        max_tokens=100,
        presence_penalty=0.5,
        seed=123,
        stop="stop",
        temperature=0.5,
        top_p=0.5,
    )

    mock_complete.return_value = mock_azure_ai_inference_chat_completion_response

    responses = await azure_ai_inference_service.get_chat_message_contents(chat_history=chat_history, settings=settings)

    mock_complete.assert_awaited_once_with(
        messages=[UserMessage(content=user_message_content)],
        model=model_id,
        model_extras=None,
        frequency_penalty=settings.frequency_penalty,
        max_tokens=settings.max_tokens,
        presence_penalty=settings.presence_penalty,
        seed=settings.seed,
        stop=settings.stop,
        temperature=settings.temperature,
        top_p=settings.top_p,
    )
    assert len(responses) == 1
    assert responses[0].role == "assistant"
    assert responses[0].content == "Hello"


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_chat_completion_with_extra_parameters(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
    mock_azure_ai_inference_chat_completion_response,
) -> None:
    """Test completion of AzureAIInferenceChatCompletion with extra parameters"""
    user_message_content: str = "Hello"
    chat_history.add_user_message(user_message_content)
    extra_parameters = {"test_key": "test_value"}

    settings = AzureAIInferenceChatPromptExecutionSettings(extra_parameters=extra_parameters)

    mock_complete.return_value = mock_azure_ai_inference_chat_completion_response

    responses = await azure_ai_inference_service.get_chat_message_contents(chat_history=chat_history, settings=settings)

    mock_complete.assert_awaited_once_with(
        messages=[UserMessage(content=user_message_content)],
        model=model_id,
        model_extras=settings.extra_parameters,
    )
    assert len(responses) == 1
    assert responses[0].role == "assistant"
    assert responses[0].content == "Hello"


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
async def test_azure_ai_inference_chat_completion_with_function_choice_behavior_fail_verification(
    azure_ai_inference_service,
    kernel,
    chat_history: ChatHistory,
) -> None:
    """Test completion of AzureAIInferenceChatCompletion with function choice behavior expect verification failure"""

    # Missing kernel
    with pytest.raises(ServiceInvalidExecutionSettingsError):
        settings = AzureAIInferenceChatPromptExecutionSettings(
            function_choice_behavior=FunctionChoiceBehavior.Auto(),
        )
        await azure_ai_inference_service.get_chat_message_contents(
            chat_history=chat_history,
            settings=settings,
            arguments=KernelArguments(),
        )

    # More than 1 responses
    with pytest.raises(ServiceInvalidExecutionSettingsError):
        settings = AzureAIInferenceChatPromptExecutionSettings(
            function_choice_behavior=FunctionChoiceBehavior.Auto(),
            extra_parameters={"n": 2},
        )
        await azure_ai_inference_service.get_chat_message_contents(
            chat_history=chat_history,
            settings=settings,
            kernel=kernel,
            arguments=KernelArguments(),
        )


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_chat_completion_with_function_choice_behavior(
    mock_complete,
    azure_ai_inference_service,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_azure_ai_inference_chat_completion_response_with_tool_call,
    mock_azure_ai_inference_chat_completion_response,
    decorated_native_function,
    disabled_model_diagnostics_test_env,
) -> None:
    """Test completion of AzureAIInferenceChatCompletion with function choice behavior"""
    user_message_content: str = "Hello"
    chat_history.add_user_message(user_message_content)

    settings = AzureAIInferenceChatPromptExecutionSettings(
        function_choice_behavior=FunctionChoiceBehavior.Auto(),
    )
    settings.function_choice_behavior.maximum_auto_invoke_attempts = 1

    # First call returns tool call, second call returns final response
    mock_complete.side_effect = [
        mock_azure_ai_inference_chat_completion_response_with_tool_call,
        mock_azure_ai_inference_chat_completion_response,
    ]

    kernel.add_function(plugin_name="TestPlugin", function=decorated_native_function)

    responses = await azure_ai_inference_service.get_chat_message_contents(
        chat_history=chat_history,
        settings=settings,
        kernel=kernel,
        arguments=KernelArguments(),
    )

    # Completion should be called twice:
    # One for the tool call and one for the last completion
    # after the maximum_auto_invoke_attempts is reached
    assert mock_complete.call_count == 2
    assert len(responses) == 1
    assert responses[0].role == "assistant"
    assert responses[0].content == "Hello"


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_chat_completion_with_function_choice_behavior_no_tool_call(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    kernel,
    chat_history: ChatHistory,
    mock_azure_ai_inference_chat_completion_response,
) -> None:
    """Test completion of AzureAIInferenceChatCompletion with function choice behavior but no tool call"""
    user_message_content: str = "Hello"
    chat_history.add_user_message(user_message_content)

    settings = AzureAIInferenceChatPromptExecutionSettings(
        function_choice_behavior=FunctionChoiceBehavior.Auto(),
    )

    mock_complete.return_value = mock_azure_ai_inference_chat_completion_response

    responses = await azure_ai_inference_service.get_chat_message_contents(
        chat_history=chat_history,
        settings=settings,
        kernel=kernel,
        arguments=KernelArguments(),
    )

    mock_complete.assert_awaited_once_with(
        messages=[UserMessage(content=user_message_content)],
        model=model_id,
        model_extras=None,
        **settings.prepare_settings_dict(),
    )
    assert len(responses) == 1
    assert responses[0].role == "assistant"
    assert responses[0].content == "Hello"


class MockResponseModel(BaseModel):
    a: int = Field(..., description="The a field")
    b: str = Field(..., description="The b field")


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_response_format_json_schema(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
    mock_azure_ai_inference_chat_completion_response,
):
    chat_history.add_user_message("Return an object with fields a and b.")
    settings = AzureAIInferenceChatPromptExecutionSettings(
        response_format=MockResponseModel,
        structured_json_response=True,
    )

    mock_complete.return_value = mock_azure_ai_inference_chat_completion_response

    _ = await azure_ai_inference_service.get_chat_message_contents(chat_history=chat_history, settings=settings)

    assert mock_complete.call_count == 1
    kwargs = mock_complete.call_args.kwargs

    assert "response_format" in kwargs
    response_format = kwargs["response_format"]
    assert isinstance(response_format, JsonSchemaFormat)
    assert response_format.name == "MockResponseModel"
    assert response_format.strict is True

    schema = response_format.schema
    assert schema["title"] == "MockResponseModel"
    assert "properties" in schema
    assert "a" in schema["properties"]
    assert schema["properties"]["a"]["type"] == "integer"
    assert "b" in schema["properties"]
    assert schema["properties"]["b"]["type"] == "string"

    assert kwargs["messages"][0].content == "Return an object with fields a and b."
    assert kwargs["model"] == model_id


# endregion chat completion


# region streaming chat completion


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_streaming_chat_completion(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
    mock_azure_ai_inference_streaming_chat_completion_response,
) -> None:
    """Test streaming completion of AzureAIInferenceChatCompletion"""
    user_message_content: str = "Hello"
    chat_history.add_user_message(user_message_content)
    settings = AzureAIInferenceChatPromptExecutionSettings()

    mock_complete.return_value = mock_azure_ai_inference_streaming_chat_completion_response

    async for messages in azure_ai_inference_service.get_streaming_chat_message_contents(chat_history, settings):
        assert len(messages) == 1
        assert messages[0].role == "assistant"
        assert messages[0].content == "Hello"

    mock_complete.assert_awaited_once_with(
        stream=True,
        messages=[UserMessage(content=user_message_content)],
        model=model_id,
        model_extras=None,
        **settings.prepare_settings_dict(),
    )


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_chat_streaming_completion_with_standard_parameters(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
    mock_azure_ai_inference_streaming_chat_completion_response,
) -> None:
    """Test streaming completion of AzureAIInferenceChatCompletion with standard OpenAI parameters"""
    user_message_content: str = "Hello"
    chat_history.add_user_message(user_message_content)

    settings = AzureAIInferenceChatPromptExecutionSettings(
        frequency_penalty=0.5,
        max_tokens=100,
        presence_penalty=0.5,
        seed=123,
        stop="stop",
        temperature=0.5,
        top_p=0.5,
    )

    mock_complete.return_value = mock_azure_ai_inference_streaming_chat_completion_response

    async for messages in azure_ai_inference_service.get_streaming_chat_message_contents(chat_history, settings):
        assert len(messages) == 1
        assert messages[0].role == "assistant"
        assert messages[0].content == "Hello"

    mock_complete.assert_awaited_once_with(
        stream=True,
        messages=[UserMessage(content=user_message_content)],
        model=model_id,
        model_extras=None,
        frequency_penalty=settings.frequency_penalty,
        max_tokens=settings.max_tokens,
        presence_penalty=settings.presence_penalty,
        seed=settings.seed,
        stop=settings.stop,
        temperature=settings.temperature,
        top_p=settings.top_p,
    )


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_streaming_chat_completion_with_extra_parameters(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
    mock_azure_ai_inference_streaming_chat_completion_response,
) -> None:
    """Test streaming completion of AzureAIInferenceChatCompletion with extra parameters"""
    user_message_content: str = "Hello"
    chat_history.add_user_message(user_message_content)
    extra_parameters = {"test_key": "test_value"}

    settings = AzureAIInferenceChatPromptExecutionSettings(extra_parameters=extra_parameters)

    mock_complete.return_value = mock_azure_ai_inference_streaming_chat_completion_response

    async for messages in azure_ai_inference_service.get_streaming_chat_message_contents(chat_history, settings):
        assert len(messages) == 1
        assert messages[0].role == "assistant"
        assert messages[0].content == "Hello"

    mock_complete.assert_awaited_once_with(
        stream=True,
        messages=[UserMessage(content=user_message_content)],
        model=model_id,
        model_extras=settings.extra_parameters,
    )


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
async def test_azure_ai_inference_streaming_chat_completion_with_function_choice_behavior_fail_verification(
    azure_ai_inference_service,
    kernel,
    chat_history: ChatHistory,
) -> None:
    """Test completion of AzureAIInferenceChatCompletion with function choice behavior expect verification failure"""

    # Missing kernel
    with pytest.raises(ServiceInvalidExecutionSettingsError):
        settings = AzureAIInferenceChatPromptExecutionSettings(
            function_choice_behavior=FunctionChoiceBehavior.Auto(),
        )
        async for _ in azure_ai_inference_service.get_streaming_chat_message_contents(
            chat_history,
            settings,
            arguments=KernelArguments(),
        ):
            pass

    # More than 1 responses
    with pytest.raises(ServiceInvalidExecutionSettingsError):
        settings = AzureAIInferenceChatPromptExecutionSettings(
            function_choice_behavior=FunctionChoiceBehavior.Auto(),
            extra_parameters={"n": 2},
        )
        async for _ in azure_ai_inference_service.get_streaming_chat_message_contents(
            chat_history,
            settings,
            kernel=kernel,
            arguments=KernelArguments(),
        ):
            pass


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_streaming_chat_completion_with_function_choice_behavior(
    mock_complete,
    azure_ai_inference_service,
    kernel: Kernel,
    chat_history: ChatHistory,
    mock_azure_ai_inference_streaming_chat_completion_response_with_tool_call,
    mock_azure_ai_inference_streaming_chat_completion_response,
    decorated_native_function,
) -> None:
    """Test streaming completion of AzureAIInferenceChatCompletion with function choice behavior."""
    user_message_content: str = "Hello"
    chat_history.add_user_message(user_message_content)

    settings = AzureAIInferenceChatPromptExecutionSettings(
        function_choice_behavior=FunctionChoiceBehavior.Auto(),
    )
    settings.function_choice_behavior.maximum_auto_invoke_attempts = 1

    mock_complete.side_effect = [
        mock_azure_ai_inference_streaming_chat_completion_response_with_tool_call,
        mock_azure_ai_inference_streaming_chat_completion_response,
    ]

    kernel.add_function(plugin_name="TestPlugin", function=decorated_native_function)

    all_messages = []
    async for messages in azure_ai_inference_service.get_streaming_chat_message_contents(
        chat_history,
        settings,
        kernel=kernel,
        arguments=KernelArguments(),
    ):
        all_messages.extend(messages)

    # Assert the number of total messages
    assert len(all_messages) == 3, f"Expected 3 messages, got {len(all_messages)}"

    # Validate the first message
    assert all_messages[0].role == "assistant", f"Unexpected role for first message: {all_messages[0].role}"
    assert all_messages[0].content == "", f"Unexpected content for first message: {all_messages[0].content}"
    assert all_messages[0].finish_reason == FinishReason.TOOL_CALLS, (
        f"Unexpected finish reason for first message: {all_messages[0].finish_reason}"
    )

    # Validate the second message
    assert all_messages[1].role == "tool", f"Unexpected role for second message: {all_messages[1].role}"
    assert all_messages[1].content == "", f"Unexpected content for second message: {all_messages[1].content}"
    assert all_messages[1].finish_reason is None

    # The auto invoke limit is reached, so a final request without function calling streams the answer
    assert mock_complete.call_count == 2
    assert "tools" not in mock_complete.call_args.kwargs
    assert all_messages[2].role == "assistant", f"Unexpected role for third message: {all_messages[2].role}"
    assert all_messages[2].content == "Hello", f"Unexpected content for third message: {all_messages[2].content}"


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_streaming_chat_completion_with_function_choice_behavior_no_tool_call(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    kernel,
    chat_history: ChatHistory,
    mock_azure_ai_inference_streaming_chat_completion_response,
) -> None:
    """Test streaming completion of AzureAIInferenceChatCompletion with function choice behavior but no tool call"""
    user_message_content: str = "Hello"
    chat_history.add_user_message(user_message_content)

    settings = AzureAIInferenceChatPromptExecutionSettings(
        function_choice_behavior=FunctionChoiceBehavior.Auto(),
    )

    mock_complete.return_value = mock_azure_ai_inference_streaming_chat_completion_response

    async for messages in azure_ai_inference_service.get_streaming_chat_message_contents(
        chat_history,
        settings,
        kernel=kernel,
        arguments=KernelArguments(),
    ):
        assert len(messages) == 1
        assert messages[0].role == "assistant"
        assert messages[0].content == "Hello"

    mock_complete.assert_awaited_once_with(
        stream=True,
        messages=[UserMessage(content=user_message_content)],
        model=model_id,
        model_extras=None,
        **settings.prepare_settings_dict(),
    )


class MockStreamingResponseModel(BaseModel):
    foo: float = Field(..., description="Foo value")
    bar: bool = Field(..., description="Bar value")


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_streaming_response_format_json_schema(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
    mock_azure_ai_inference_streaming_chat_completion_response,
):
    chat_history.add_user_message("Stream a response with foo and bar.")
    settings = AzureAIInferenceChatPromptExecutionSettings(
        response_format=MockStreamingResponseModel,
        structured_json_response=True,
    )

    mock_complete.return_value = mock_azure_ai_inference_streaming_chat_completion_response

    messages = []
    async for chunk in azure_ai_inference_service.get_streaming_chat_message_contents(chat_history, settings):
        messages.extend(chunk)

    assert mock_complete.call_count == 1
    kwargs = mock_complete.call_args.kwargs
    assert "response_format" in kwargs
    response_format = kwargs["response_format"]
    assert isinstance(response_format, JsonSchemaFormat)
    assert response_format.name == "MockStreamingResponseModel"
    assert response_format.strict is True
    schema = response_format.schema
    assert schema["title"] == "MockStreamingResponseModel"
    assert "foo" in schema["properties"]
    assert schema["properties"]["foo"]["type"] == "number"
    assert "bar" in schema["properties"]
    assert schema["properties"]["bar"]["type"] == "boolean"
    assert kwargs["stream"] is True
    assert kwargs["model"] == model_id


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_streaming_parallel_tool_calls_keep_their_index(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
) -> None:
    """Test that streamed parallel tool calls use the tool call index, not the choice index."""

    def chunk(tool_call: dict) -> StreamingChatCompletionsUpdate:
        return StreamingChatCompletionsUpdate({
            "id": "test_id",
            "created": 0,
            "model": model_id,
            "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [tool_call]}}],
        })

    stream = MagicMock()
    stream.__aiter__.return_value = [
        chunk({"index": 0, "id": "call_1", "function": {"name": "Weather-get_weather", "arguments": ""}}),
        chunk({"index": 0, "function": {"arguments": '{"city": "Paris"}'}}),
        chunk({"index": 1, "id": "call_2", "function": {"name": "Time-get_time", "arguments": ""}}),
        chunk({"index": 1, "function": {"arguments": '{"zone": "Tokyo"}'}}),
    ]
    mock_complete.return_value = stream
    chat_history.add_user_message("What is the weather in Paris and the time in Tokyo?")

    full_message = None
    async for messages in azure_ai_inference_service.get_streaming_chat_message_contents(
        chat_history, AzureAIInferenceChatPromptExecutionSettings()
    ):
        full_message = messages[0] if full_message is None else full_message + messages[0]

    function_calls = [item for item in full_message.items if isinstance(item, FunctionCallContent)]
    assert [(fc.id, fc.index, fc.name, fc.arguments) for fc in function_calls] == [
        ("call_1", 0, "Weather-get_weather", '{"city": "Paris"}'),
        ("call_2", 1, "Time-get_time", '{"zone": "Tokyo"}'),
    ]


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_streaming_tool_calls_without_index_use_their_position(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
) -> None:
    """Test that tool calls without an index in a single delta are indexed by their position."""
    stream = MagicMock()
    stream.__aiter__.return_value = [
        StreamingChatCompletionsUpdate({
            "id": "test_id",
            "created": 0,
            "model": model_id,
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "function": {"name": "Weather-get_weather", "arguments": '{"city": "Paris"}'},
                            },
                            {"id": "call_2", "function": {"name": "Time-get_time", "arguments": '{"zone": "Tokyo"}'}},
                        ],
                    },
                }
            ],
        })
    ]
    mock_complete.return_value = stream
    chat_history.add_user_message("What is the weather in Paris and the time in Tokyo?")

    messages = [
        message
        async for chunk in azure_ai_inference_service.get_streaming_chat_message_contents(
            chat_history, AzureAIInferenceChatPromptExecutionSettings()
        )
        for message in chunk
    ]

    function_calls = [item for item in messages[0].items if isinstance(item, FunctionCallContent)]
    assert [(fc.id, fc.index) for fc in function_calls] == [("call_1", 0), ("call_2", 1)]


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_streaming_tool_calls_without_index_keep_their_index_across_deltas(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
) -> None:
    """Test that tool calls without an index keep the index given to their call ID across deltas."""

    def _update(tool_calls: list[dict]) -> StreamingChatCompletionsUpdate:
        return StreamingChatCompletionsUpdate({
            "id": "test_id",
            "created": 0,
            "model": model_id,
            "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": tool_calls}}],
        })

    stream = MagicMock()
    stream.__aiter__.return_value = [
        _update([
            {"id": "call_1", "function": {"name": "Weather-get_weather", "arguments": '{"city": "Paris"}'}},
            {"id": "call_2", "function": {"name": "Time-get_time", "arguments": '{"zone": '}},
        ]),
        _update([
            {"id": "call_2", "function": {"arguments": '"Tokyo"}'}},
            {"id": "call_3", "function": {"name": "Weather-get_weather", "arguments": '{"city": "Lagos"}'}},
        ]),
    ]
    mock_complete.return_value = stream
    chat_history.add_user_message("What is the weather in Paris and the time in Tokyo?")

    messages = [
        message
        async for chunk in azure_ai_inference_service.get_streaming_chat_message_contents(
            chat_history, AzureAIInferenceChatPromptExecutionSettings()
        )
        for message in chunk
    ]

    full_message = messages[0] + messages[1]
    function_calls = [item for item in full_message.items if isinstance(item, FunctionCallContent)]
    assert [(fc.id, fc.index, fc.arguments) for fc in function_calls] == [
        ("call_1", 0, '{"city": "Paris"}'),
        ("call_2", 1, '{"zone": "Tokyo"}'),
        ("call_3", 2, '{"city": "Lagos"}'),
    ]


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_streaming_tool_calls_without_index_are_tracked_per_choice(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
) -> None:
    """Test that tool call indexes are tracked per choice and a later delta without an ID joins its call."""

    def _choice(choice_index: int, tool_call: dict) -> dict:
        return {"index": choice_index, "delta": {"role": "assistant", "tool_calls": [tool_call]}}

    def _update(choices: list[dict]) -> StreamingChatCompletionsUpdate:
        return StreamingChatCompletionsUpdate({"id": "test_id", "created": 0, "model": model_id, "choices": choices})

    stream = MagicMock()
    stream.__aiter__.return_value = [
        _update([
            _choice(0, {"id": "call_1", "function": {"name": "Weather-get_weather", "arguments": '{"city": '}}),
            _choice(1, {"id": "call_2", "function": {"name": "Weather-get_weather", "arguments": '{"city": '}}),
        ]),
        _update([
            _choice(0, {"function": {"arguments": '"Paris"}'}}),
            _choice(1, {"function": {"arguments": '"Lagos"}'}}),
        ]),
    ]
    mock_complete.return_value = stream
    chat_history.add_user_message("What is the weather in Paris?")

    messages_per_choice: dict[int, list] = {}
    async for chunk in azure_ai_inference_service.get_streaming_chat_message_contents(
        chat_history, AzureAIInferenceChatPromptExecutionSettings()
    ):
        for message in chunk:
            messages_per_choice.setdefault(message.choice_index, []).append(message)

    for choice_index, call_id, city in [(0, "call_1", "Paris"), (1, "call_2", "Lagos")]:
        first, second = messages_per_choice[choice_index]
        function_calls = [item for item in (first + second).items if isinstance(item, FunctionCallContent)]
        assert [(fc.id, fc.index, fc.arguments) for fc in function_calls] == [(call_id, 0, f'{{"city": "{city}"}}')]


@pytest.mark.parametrize(
    "azure_ai_inference_service",
    [AzureAIInferenceChatCompletion.__name__],
    indirect=True,
)
@patch.object(ChatCompletionsClient, "complete", new_callable=AsyncMock)
async def test_azure_ai_inference_streaming_tool_call_delta_without_id_or_index_follows_last_indexed_call(
    mock_complete,
    azure_ai_inference_service,
    model_id,
    chat_history: ChatHistory,
) -> None:
    """Test that a delta with only an index makes that call the most recent one for later deltas without either."""

    def _update(tool_calls: list[dict]) -> StreamingChatCompletionsUpdate:
        return StreamingChatCompletionsUpdate({
            "id": "test_id",
            "created": 0,
            "model": model_id,
            "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": tool_calls}}],
        })

    stream = MagicMock()
    stream.__aiter__.return_value = [
        _update([
            {"id": "call_1", "function": {"name": "Weather-get_weather", "arguments": '{"city": '}},
            {"id": "call_2", "function": {"name": "Time-get_time", "arguments": '{"zone": "Tokyo"}'}},
        ]),
        _update([{"index": 0, "function": {"arguments": '"Pa'}}]),
        _update([{"function": {"arguments": 'ris"}'}}]),
    ]
    mock_complete.return_value = stream
    chat_history.add_user_message("What is the weather in Paris and the time in Tokyo?")

    messages = [
        message
        async for chunk in azure_ai_inference_service.get_streaming_chat_message_contents(
            chat_history, AzureAIInferenceChatPromptExecutionSettings()
        )
        for message in chunk
    ]

    full_message = messages[0] + messages[1] + messages[2]
    function_calls = [item for item in full_message.items if isinstance(item, FunctionCallContent)]
    assert [(fc.id, fc.index, fc.arguments) for fc in function_calls] == [
        ("call_1", 0, '{"city": "Paris"}'),
        ("call_2", 1, '{"zone": "Tokyo"}'),
    ]


# endregion streaming chat completion
